"""深度模型 walk-forward 实验（方案 6.2 / 7，W7-10 M4）。

用法：
    python -m pipeline.experiments.run_dl --arch lstm --horizons 5
    python -m pipeline.experiments.run_dl --arch lstm,cnn_lstm,lstm_attn,transformer --horizons 1,5,10
    python -m pipeline.experiments.run_dl --arch lstm --horizons 5 --fold-limit 2 --epoch-limit 3   # 冒烟
    python -m pipeline.experiments.run_dl --arch lstm --horizons 5 --final   # 评估后训练终模型并注册

协议与基线完全对齐（同折、同标签、同指标、同明细 schema——供 DM 与回测复用）：
- 逐 horizon 独立模型（与基线逐 h fit 相同口径）
- 折内标准化：标量特征 FoldScaler（train-only）；序列特征按 train 行全时间步
  统计的均值方差缩放（无跨折信息）
- 类别不平衡：加权 CE 逆频率（训练段统计）
- 早停：val 段损失 = 加权 CE + 0.5×pinball，patience=6，上限 80 轮
- 预测明细（含分位区间）存 Parquet；指标入 experiment_record
"""

import argparse
import json
import logging
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from ..evaluation.walkforward import observed_by, training_masks
from .. import config
from ..db import get_conn
from ..evaluation import generate_folds, FoldScaler, summarize_predictions
from ..features.builder import load_dataset, feature_columns, FEATURE_VERSION
from ..features.sequences import build_sequences, build_dl_inputs, SEQ_FEATURES
from ..models.common import (
    DLConfig, SEED, LABELS, build_model, class_weights, train_dl_model,
    predict, save_artifact,
)
from ..features.builder import _load_quotes

logger = logging.getLogger("pipeline.run_dl")

ARCH_TYPES = {
    "lstm": "LSTM", "cnn_lstm": "CNN_LSTM",
    "lstm_attn": "LSTM_ATTN", "transformer": "TRANSFORMER",
}
CLS_CODE = {lab: i for i, lab in enumerate(LABELS)}   # UP=0, FLAT=1, DOWN=2


def _scale_seq(train_seq: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """序列特征折内统计量（train 行、全时间步、per-feature）。"""
    flat = train_seq.reshape(-1, train_seq.shape[-1])
    mean = np.nanmean(flat, axis=0)
    std = np.nanstd(flat, axis=0)
    std[std < 1e-12] = 1.0
    return mean.astype(np.float32), std.astype(np.float32)


def _apply_scale(x: np.ndarray, mean: np.ndarray, std: np.ndarray) -> np.ndarray:
    out = (x - mean) / std
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)


def _insert_experiment(model_id: str, model_type: str, metrics: dict,
                       dm_path: str | None, extra_cfg: dict) -> int:
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO experiment_record
                (model_id, config_json, data_snapshot_version, feature_version,
                 metrics_json, dm_matrix_path, seed)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (model_id, json.dumps(extra_cfg, ensure_ascii=False),
             metrics.get("data_version"), FEATURE_VERSION,
             json.dumps(metrics, ensure_ascii=False, default=str), dm_path, SEED),
        )
        conn.commit()
        return cur.lastrowid


def _upsert_registry(model_id: str, model_type: str, metrics: dict,
                     artifact_path: str | None, status: str = "INACTIVE",
                     train_window: str = "expanding 2010~test-2y") -> None:
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO model_registry
                (model_id, model_type, feature_version, window_l, horizons,
                 train_window, metrics_summary, artifact_path, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) AS new
            ON DUPLICATE KEY UPDATE
                metrics_summary = new.metrics_summary, artifact_path = new.artifact_path,
                status = new.status, feature_version = new.feature_version
            """,
            (model_id, model_type, FEATURE_VERSION, 60, "1,5,10",
             train_window,
             json.dumps(metrics.get("overall", {}), ensure_ascii=False, default=str),
             artifact_path, status),
        )
        conn.commit()


def _build_ret_paths(ds: pd.DataFrame, quotes: pd.DataFrame, h: int) -> np.ndarray:
    """逐日累计收益路径目标（n, h）：第 k 列 = 未来第 k 个有效交易日累计对数收益。

    多步分位回归头的监督目标（方案扩展：走势路径可视化用），与 builder 的
    y_ret_h{k} 同口径（shift 在有效交易日序列上）。NaN 保留（末端不可观测）。
    """
    out = np.full((len(ds), h), np.nan, dtype=np.float32)
    idx_by_asset = {code: ds.index[ds["asset_code"] == code].to_numpy()
                    for code in ds["asset_code"].unique()}
    for code, g in quotes.groupby("asset_code"):
        if code not in idx_by_asset:
            continue
        valid = g[g["close"].notna()].sort_values("trade_date")
        logc = np.log(valid["close"].to_numpy(dtype=float))
        dates = valid["trade_date"].to_numpy()
        date2row = {d: i for i, d in enumerate(dates)}
        rows = idx_by_asset[code]
        ds_dates = ds.loc[rows, "trade_date"].to_numpy()
        for k in range(1, h + 1):
            fwd = pd.Series(logc).shift(-k) - logc
            fwd_map = dict(zip(dates, fwd))
            out[rows, k - 1] = [fwd_map.get(d, np.nan) for d in ds_dates]
    return out


def _load_all():
    quotes, ind = _load_quotes()
    # 直接复用 builder 的组合入口
    from ..features.builder import build_dataset
    ds = build_dataset(quotes, ind)
    seqs = build_sequences(quotes)
    scalar_cols = feature_columns(ds)
    X_seq, X_sca, s_idx, _ = build_dl_inputs(ds, seqs, scalar_cols)
    return ds, quotes, X_seq, X_sca, s_idx, scalar_cols


def _row_preds(model_id, fold, h, te, label_col, ret_col, labels, probs, quants) -> list[dict]:
    rows = []
    for i, r in enumerate(te.itertuples(index=False)):
        rows.append({
            "model_id": model_id,
            "fold": fold.fold_id,
            "horizon": h,
            "asset_code": r.asset_code,
            "as_of_date": r.trade_date,
            "y_true": getattr(r, label_col),
            "y_pred": labels[i],
            "prob_up": probs[i, 0],
            "prob_flat": probs[i, 1],
            "prob_down": probs[i, 2],
            "market_state": getattr(r, "market_state"),
            "y_ret": getattr(r, ret_col),
            "ret_pred": quants[i, -1, 1],        # q50 点预测（路径末点 = h 日累计）
            "interval_low": quants[i, -1, 0],    # q05
            "interval_high": quants[i, -1, 2],   # q95
        })
    return rows


def run(archs: list[str], horizons: list[int], fold_limit: int | None = None,
        epoch_limit: int | None = None, final: bool = False, device: str = "cpu") -> dict:
    ds, quotes, X_seq, X_sca, s_idx, scalar_cols = _load_all()

    # market_state 列（分状态切片）
    with get_conn() as conn:
        ms = pd.read_sql(
            "SELECT stock_code, trade_date, market_state FROM trend_analysis_daily", conn
        ).rename(columns={"stock_code": "asset_code"})
    ds = ds.merge(ms, on=["asset_code", "trade_date"], how="left")

    with get_conn() as conn:
        data_version = int(pd.read_sql(
            "SELECT COALESCE(MAX(data_version), 0) AS v FROM index_daily", conn)["v"].iloc[0])

    folds = generate_folds()
    if fold_limit:
        folds = folds[:fold_limit]
    dates = pd.to_datetime(ds["trade_date"])
    ds["_d"] = dates

    label_col = lambda h: f"y_label_h{h}"      # noqa: E731
    ret_col = lambda h: f"y_ret_h{h}"          # noqa: E731
    ok_seq = ~np.isnan(X_seq[:, -1, 0])         # 有完整 60 步窗口的样本
    # 逐日累计收益路径（多步分位回归目标，h 步 × 分位）
    y_paths = {h: _build_ret_paths(ds, quotes, h) for h in horizons}

    exp_ids: dict[str, int] = {}
    summaries: dict = {"status": "SUCCESS", "models": {}, "folds": len(folds), "horizons": horizons}

    for arch in archs:
        model_type = ARCH_TYPES[arch]
        for h in horizons:
            model_id = f"{arch}_h{h}"
            pred_rows: list[dict] = []
            fold_history: dict[str, dict] = {}   # 训练留痕：逐折曲线即时落盘
            history_path = Path(config.ARTIFACT_DIR) / "experiments" / f"{model_id}_train_history.json"
            for fold in folds:
                train, valid = training_masks(ds, h, fold)
                tr_mask = train & ds[label_col(h)].notna() & ok_seq
                va_mask = valid & ds[label_col(h)].notna() & ok_seq
                te_mask = (ds["_d"] >= fold.test_start) & (ds["_d"] <= fold.test_end) \
                    & ds[label_col(h)].notna() & ok_seq
                tr_i = np.where(tr_mask)[0]
                va_i = np.where(va_mask)[0]
                te_i = np.where(te_mask)[0]
                if not len(tr_i) or not len(te_i):
                    continue

                # 折内标准化（train-only 统计量）
                sm, ss = _scale_seq(X_seq[tr_i])
                fsc = FoldScaler().fit(X_sca[tr_i])
                Xtr_seq, Xva_seq, Xte_seq = (_apply_scale(X_seq[i], sm, ss) for i in (tr_i, va_i, te_i))
                Xtr_sca = fsc.transform(X_sca[tr_i])
                Xva_sca = fsc.transform(X_sca[va_i]) if len(va_i) else np.zeros((0, X_sca.shape[1]))
                Xte_sca = fsc.transform(X_sca[te_i])

                ytr_cls = ds.iloc[tr_i][label_col(h)].map(CLS_CODE).to_numpy(dtype=np.int64)
                yva_cls = ds.iloc[va_i][label_col(h)].map(CLS_CODE).to_numpy(dtype=np.int64) if len(va_i) else np.zeros(0, dtype=np.int64)
                ytr_ret = np.nan_to_num(y_paths[h][tr_i])
                yva_ret = np.nan_to_num(y_paths[h][va_i]) if len(va_i) else np.zeros((0, h), dtype=np.float32)

                cfg = DLConfig(
                    model_id=f"{model_id}_fold{fold.fold_id}", model_type=model_type,
                    horizon=h, input_dim=X_seq.shape[-1], scalar_dim=X_sca.shape[1],
                )
                model = build_model(cfg)
                hist = train_dl_model(
                    model, Xtr_seq, Xtr_sca, ytr_cls, ytr_ret, s_idx[tr_i],
                    Xva_seq, Xva_sca, yva_cls, yva_ret, s_idx[va_i],
                    class_w=class_weights(ds.iloc[tr_i][label_col(h)].to_numpy()),
                    epochs=epoch_limit or 80, verbose=True, device=device,
                )
                labels, probs, quants = predict(model, Xte_seq, Xte_sca, s_idx[te_i], device=device)

                te = ds.iloc[te_i][["asset_code", "trade_date", "market_state",
                                    label_col(h), ret_col(h)]].copy()
                pred_rows.extend(_row_preds(model_id, fold, h, te,
                                            label_col(h), ret_col(h), labels, probs, quants))

                # 训练留痕（规约：可复现性）：逐折曲线 + 配置即时写盘（中断不丢）
                fold_history[f"fold{fold.fold_id}"] = {
                    "test_year": fold.test_year,
                    "train_range": f"{fold.train_start}~{fold.train_end}",
                    "val_range": f"{fold.val_start}~{fold.val_end}",
                    "n_train": int(len(tr_i)), "n_val": int(len(va_i)), "n_test": int(len(te_i)),
                    "epochs_run": hist["epochs_run"], "best_val": hist["best_val"],
                    "history": hist["history"],
                }
                history_path.write_text(json.dumps({
                    "model_id": model_id, "arch": model_type, "horizon": h,
                    "seed": SEED, "data_version": data_version,
                    "protocol": "walk-forward expanding, test 2015-2025",
                    "recorded_at": str(date.today()),
                    "folds": fold_history,
                }, ensure_ascii=False, indent=1), encoding="utf-8")

                logger.info("%s fold %d（test %d）完成：epochs=%d best_val=%.5f，累计 %d 条（history 已留痕）",
                            model_id, fold.fold_id, fold.test_year,
                            hist["epochs_run"], hist["best_val"], len(pred_rows))
                # 折模型权重不落盘（评估折模型；serving 用终模型工件——训练曲线已留痕可复现）

            preds = pd.DataFrame(pred_rows)
            pred_path = Path(config.ARTIFACT_DIR) / "experiments" / f"{model_id}_preds.parquet"
            preds.to_parquet(pred_path, index=False)

            metrics = summarize_predictions(preds)
            metrics["data_version"] = data_version
            metrics["pred_parquet"] = str(pred_path)
            metrics["train_history_path"] = str(history_path)
            metrics["n_predictions"] = int(len(preds))
            metrics["per_fold_training"] = {
                k: {"epochs_run": v["epochs_run"], "best_val": v["best_val"]}
                for k, v in fold_history.items()
            }
            exp_id = _insert_experiment(model_id, model_type, metrics, None, {
                "protocol": "walk-forward expanding, test 2015-2025",
                "arch": model_type, "horizon": h,
                "loss": "weighted CE + 0.5*pinball",
                "early_stop": "val multi-task loss, patience 6, max 80 epochs",
                "seed": SEED, "fold_epoch_limit": epoch_limit,
                "train_history": str(history_path),
            })
            exp_ids[model_id] = exp_id
            _upsert_registry(model_id, model_type, metrics, None, "INACTIVE")
            o = metrics["overall"]
            logger.info("%s：exp#%d Acc=%.4f MacroF1=%.4f n=%d",
                        model_id, exp_id, o["accuracy"], o["macro_f1"], o["n"])
            summaries["models"][model_id] = {"exp_id": exp_id, "overall": o}

            if final:
                _train_final(arch, model_type, h, ds, X_seq, X_sca, s_idx, ok_seq,
                             scalar_cols, data_version, epoch_limit, device=device,
                             quotes=quotes)

    return summaries


def _train_final(arch, model_type, h, ds, X_seq, X_sca, s_idx, ok_seq,
                 scalar_cols, data_version, epoch_limit, device: str = "cpu",
                 quotes: pd.DataFrame | None = None, train_start: str | None = None,
                 model_id: str | None = None, extra_metrics: dict | None = None) -> str:
    """终模型：全历史训练（as_of 最新），工件注册 ACTIVE（serving 用）。

    多步分位回归头：监督目标为 1..h 逐日累计收益路径（走势可视化用）。
    train_start 非空时只用 [train_start, 最新] 的短窗口训练（切分口径与
    run_window._split 一致：val = min(365 天, 20% 窗口)，便于按样本外实验选窗口）。
    """
    model_id = model_id or f"{arch}_h{h}"
    label_col = f"y_label_h{h}"
    tr_mask = ds[label_col].notna() & ok_seq
    window_desc = f"full 2010~{date.today()}"
    if train_start:
        tr_mask &= ds["_d"] >= pd.Timestamp(train_start)
        window_desc = f"{train_start}~{date.today()}"
    # 早停参照：train_start 时取窗口末端（20% 且 ≤365 天）；全历史时取末端 1 年
    d_end = ds["_d"].max()
    if train_start:
        cut = (d_end - min(pd.Timedelta(days=365), (d_end - pd.Timestamp(train_start)) * 0.2)).normalize()
    else:
        cut = d_end - pd.Timedelta(days=365)
    va_mask = tr_mask & (ds["_d"] > cut)
    trm = tr_mask & observed_by(ds, h, cut) if va_mask.sum() > 2000 else tr_mask
    if not trm.any():
        raise ValueError("剔除跨段标签后无可用训练样本")
    tr_i, va_i = np.where(trm)[0], np.where(va_mask)[0] if va_mask.sum() > 2000 else np.array([], dtype=int)

    sm, ss = _scale_seq(X_seq[tr_i])
    fsc = FoldScaler().fit(X_sca[tr_i])
    Xtr = _apply_scale(X_seq[tr_i], sm, ss)
    Xva = _apply_scale(X_seq[va_i], sm, ss) if len(va_i) else np.zeros((0, X_seq.shape[1], X_seq.shape[2]), dtype=np.float32)
    Xtr_sca = fsc.transform(X_sca[tr_i])
    Xva_sca = fsc.transform(X_sca[va_i]) if len(va_i) else np.zeros((0, X_sca.shape[1]))
    ytr_cls = ds.iloc[tr_i][label_col].map(CLS_CODE).to_numpy(dtype=np.int64)
    yva_cls = ds.iloc[va_i][label_col].map(CLS_CODE).to_numpy(dtype=np.int64) if len(va_i) else np.zeros(0, dtype=np.int64)
    if quotes is not None:
        y_path = _build_ret_paths(ds, quotes, h)
    else:
        y_path = np.stack([ds[f"y_ret_h{h}"].to_numpy(dtype=np.float32)], axis=1)
    ytr_ret = np.nan_to_num(y_path[tr_i])
    yva_ret = np.nan_to_num(y_path[va_i]) if len(va_i) else np.zeros((0, h), dtype=np.float32)

    mapping = ds[["stock_id", "asset_code"]].drop_duplicates().sort_values("stock_id")
    if mapping["stock_id"].tolist() != list(range(len(mapping))):
        raise ValueError("训练样本未覆盖完整的股票编号表")
    cfg = DLConfig(
        model_id=model_id, model_type=model_type, horizon=h,
        num_stocks=len(mapping), stock_codes=mapping["asset_code"].tolist(),
        input_dim=X_seq.shape[-1], scalar_dim=X_sca.shape[1],
        train_window=window_desc, as_of=str(d_end.date()),
    )
    import torch
    torch.manual_seed(SEED)   # 终模型初始化可复现
    model = build_model(cfg)
    hist = train_dl_model(
        model, Xtr, Xtr_sca, ytr_cls, ytr_ret, s_idx[tr_i],
        Xva, Xva_sca, yva_cls, yva_ret, s_idx[va_i],
        class_w=class_weights(ds.iloc[tr_i][label_col].to_numpy()),
        epochs=epoch_limit or 80, device=device,
    )
    art_dir = Path(config.ARTIFACT_DIR) / "models" / model_id
    metrics = {"final_train": {"epochs": hist["epochs_run"], "best_val": hist["best_val"]},
               "trained_at": str(date.today()), "data_version": data_version}
    if extra_metrics:
        metrics.update(extra_metrics)
    save_artifact(model, cfg, fsc, metrics, art_dir, seq_stats=(sm, ss))
    _upsert_registry(model_id, model_type, {"overall": metrics}, str(art_dir), "ACTIVE",
                     train_window=window_desc)
    logger.info("终模型 %s 注册 ACTIVE：%s", model_id, art_dir)
    return str(art_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="深度模型 walk-forward 实验")
    parser.add_argument("--arch", default="lstm",
                        help="逗号分隔：lstm,cnn_lstm,lstm_attn,transformer")
    parser.add_argument("--horizons", default="1,5,10")
    parser.add_argument("--fold-limit", type=int, default=None, help="只跑前 N 折（冒烟）")
    parser.add_argument("--epoch-limit", type=int, default=None, help="上限轮数（冒烟）")
    parser.add_argument("--final", action="store_true", help="评估后训练终模型并注册 ACTIVE")
    parser.add_argument("--device", default=None,
                        help="cpu / cuda（默认自动：CUDA 可用即 cuda）")
    parser.add_argument("--json", dest="json_out", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    if args.device:
        device = args.device
    else:
        try:
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"
        except ImportError:
            device = "cpu"
    if device == "cuda":
        logger.info("使用 GPU：%s", __import__("torch").cuda.get_device_name(0))
    archs = [a.strip() for a in args.arch.split(",") if a.strip() in ARCH_TYPES]
    horizons = [int(x) for x in args.horizons.split(",")]
    try:
        results = run(archs, horizons, fold_limit=args.fold_limit,
                      epoch_limit=args.epoch_limit, final=args.final, device=device)
    except Exception as exc:  # noqa: BLE001
        logger.exception("DL 实验失败: %s", exc)
        results = {"status": "FAILED", "error": str(exc)}
    if args.json_out:
        print(json.dumps(results, ensure_ascii=False, indent=2, default=str))
    return 0 if results.get("status") == "SUCCESS" else 1


if __name__ == "__main__":
    sys.exit(main())
