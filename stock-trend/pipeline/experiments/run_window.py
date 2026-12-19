"""训练窗口对照实验：短窗口（近 N 年）vs 全历史 expanding。

动机：检验"训练数据时间跨度太长导致预测不准"的假设。做法：同一测试段
（半年度滚动折，每折只向前看）上仅改变训练窗口长度，样本外对比，多种子
平均（短窗口样本少、方差大，单种子结论不可靠）。

每折切分（test_start = ts）：
    train = [ts - w 年, val_start - purge]   w=None 表示 2010 起全历史
    val   = [ts - min(365 天, 0.2×窗口), ts)  早停用
    test  = [ts, ts + 6 个月)
折内标准化、类别加权、损失、早停与 run_dl 完全一致（复用同一批函数）。

用法：
    python3 -m pipeline.experiments.run_window --arch lstm --horizons 1,5 \
        --windows 1,2,3,5 --seeds 42,7,2026
    python3 -m pipeline.experiments.run_window --arch lstm --horizons 1,5 --windows full
    python3 -m pipeline.experiments.run_window --report --arch lstm --horizons 1,5
"""

import argparse
import json
import logging
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from ..evaluation.walkforward import observed_by
from .. import config
from ..db import get_conn
from ..evaluation import FoldScaler, summarize_predictions
from ..experiments.run_dl import (
    ARCH_TYPES, CLS_CODE, _apply_scale, _build_ret_paths, _load_all, _scale_seq,
)
from ..models.common import DLConfig, build_model, class_weights, predict, train_dl_model

logger = logging.getLogger("pipeline.run_window")

OUT_DIR = Path(config.ARTIFACT_DIR) / "experiments" / "window"
DATA_START = pd.Timestamp("2010-01-01")
FOLD_MONTHS = 6
DEFAULT_TEST_START = "2022-07-01"


def _mid(arch: str, h: int, w) -> str:
    return f"{arch}_h{h}_w{'full' if w is None else w}"


def _folds(test_start: pd.Timestamp, data_end: pd.Timestamp) -> list[dict]:
    out, ts = [], test_start
    while ts <= data_end:
        te = min(ts + pd.DateOffset(months=FOLD_MONTHS) - pd.Timedelta(days=1), data_end)
        out.append({"fold": len(out) + 1, "test_start": ts, "test_end": te})
        ts = ts + pd.DateOffset(months=FOLD_MONTHS)
    return out


def _split(ts: pd.Timestamp, w, h: int):
    """返回 (train_start, train_end, val_start)。"""
    train_start = DATA_START if w is None else ts - pd.DateOffset(months=round(w * 12))
    val_len = min(pd.Timedelta(days=365), (ts - train_start) * 0.2)
    val_start = (ts - val_len).normalize()
    return train_start, val_start - pd.Timedelta(days=1), val_start


def _one_fold(ds, X_seq, X_sca, s_idx, ok_seq, y_path, arch, h, w, f, seed, device, epoch_limit):
    label_col = f"y_label_h{h}"
    ts = f["test_start"]
    train_start, train_end, val_start = _split(ts, w, h)
    base = ds[label_col].notna() & ok_seq
    d = ds["_d"]
    tr_i = np.where(base & (d >= train_start) & observed_by(ds, h, train_end))[0]
    va_i = np.where(base & (d >= val_start) & observed_by(ds, h, ts - pd.Timedelta(days=1)))[0]
    te_i = np.where(base & (d >= ts) & (d <= f["test_end"]))[0]
    if not len(tr_i) or not len(va_i) or not len(te_i):
        return None, None

    sm, ss = _scale_seq(X_seq[tr_i])
    fsc = FoldScaler().fit(X_sca[tr_i])
    Xtr_seq, Xva_seq, Xte_seq = (_apply_scale(X_seq[i], sm, ss) for i in (tr_i, va_i, te_i))
    Xtr_sca, Xva_sca, Xte_sca = (fsc.transform(X_sca[i]) for i in (tr_i, va_i, te_i))
    ytr_cls = ds.iloc[tr_i][label_col].map(CLS_CODE).to_numpy(dtype=np.int64)
    yva_cls = ds.iloc[va_i][label_col].map(CLS_CODE).to_numpy(dtype=np.int64)

    import torch
    torch.manual_seed(seed)
    cfg = DLConfig(
        model_id=f"{_mid(arch, h, w)}_fold{f['fold']}_s{seed}", model_type=ARCH_TYPES[arch],
        horizon=h, input_dim=X_seq.shape[-1], scalar_dim=X_sca.shape[-1],
        train_window="full" if w is None else f"{w}y",
    )
    model = build_model(cfg)
    hist = train_dl_model(
        model, Xtr_seq, Xtr_sca, ytr_cls, np.nan_to_num(y_path[tr_i]), s_idx[tr_i],
        Xva_seq, Xva_sca, yva_cls, np.nan_to_num(y_path[va_i]), s_idx[va_i],
        class_w=class_weights(ds.iloc[tr_i][label_col].to_numpy()),
        epochs=epoch_limit or 80, verbose=False, device=device, seed=seed,
    )
    labels, probs, quants = predict(model, Xte_seq, Xte_sca, s_idx[te_i], device=device)

    te = ds.iloc[te_i][["asset_code", "trade_date", label_col]]
    rows = [{
        "model_id": _mid(arch, h, w), "fold": f["fold"], "seed": seed, "horizon": h,
        "asset_code": r.asset_code, "as_of_date": r.trade_date, "y_true": getattr(r, label_col),
        "y_pred": labels[i], "prob_up": probs[i, 0], "prob_flat": probs[i, 1],
        "prob_down": probs[i, 2], "ret_pred": quants[i, -1, 1],
    } for i, r in enumerate(te.itertuples(index=False))]
    info = {
        "test_range": f"{ts.date()}~{f['test_end'].date()}",
        "train_range": f"{train_start.date()}~{train_end.date()}",
        "val_range": f"{val_start.date()}~{(ts - pd.Timedelta(days=1)).date()}",
        "n_train": int(len(tr_i)), "n_val": int(len(va_i)), "n_test": int(len(te_i)),
        "epochs_run": hist["epochs_run"], "best_val": hist["best_val"], "history": hist["history"],
    }
    return rows, info


def _metrics(preds: pd.DataFrame) -> dict:
    m = summarize_predictions(preds)["overall"]
    nonflat = preds["y_pred"] != "FLAT"
    fold_acc = preds.assign(ok=(preds["y_true"] == preds["y_pred"]).astype(float)).groupby("fold")["ok"].mean()
    return {
        "accuracy": m["accuracy"], "macro_f1": m["macro_f1"], "n": m["n"],
        "majority_acc": m["reference"]["majority_acc"],
        "dir_hit_nonflat_pred": round(float((preds.loc[nonflat, "y_true"] == preds.loc[nonflat, "y_pred"]).mean()), 4),
        "pred_flat_share": round(float(1 - nonflat.mean()), 4),
        "per_fold_acc": {str(k): round(float(v), 4) for k, v in fold_acc.items()},
    }


def run(archs, horizons, windows, seeds, test_start, epoch_limit, device) -> dict:
    ds, quotes, X_seq, X_sca, s_idx, scalar_cols = _load_all()
    ds["_d"] = pd.to_datetime(ds["trade_date"])
    ok_seq = ~np.isnan(X_seq[:, -1, 0])
    data_end = ds["_d"].max()
    y_paths = {h: _build_ret_paths(ds, quotes, h) for h in horizons}
    folds = _folds(pd.Timestamp(test_start), data_end)
    logger.info("测试折 %d 个：%s ~ %s", len(folds), folds[0]["test_start"].date(), folds[-1]["test_end"].date())
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    out = {}
    for arch in archs:
        for h in horizons:
            for w in windows:
                mid = _mid(arch, h, w)
                hist = {"model_id": mid, "arch": ARCH_TYPES[arch], "horizon": h,
                        "window_years": "full" if w is None else w, "seeds": seeds,
                        "protocol": "rolling-window walk-forward, val=min(365d, 20% window), "
                                    f"semi-annual test from {test_start}",
                        "recorded_at": str(date.today()), "folds": {}}
                all_rows = []
                for f in folds:
                    slot = hist["folds"][f"fold{f['fold']}"] = {"seeds": {}}
                    for seed in seeds:
                        rows, info = _one_fold(ds, X_seq, X_sca, s_idx, ok_seq, y_paths[h],
                                               arch, h, w, f, seed, device, epoch_limit)
                        if rows is None:
                            continue
                        all_rows.extend(rows)
                        slot["seeds"][str(seed)] = info
                        # 训练留痕：每折每种训完即落盘（中断不丢）
                        (OUT_DIR / f"{mid}_train_history.json").write_text(
                            json.dumps(hist, ensure_ascii=False, indent=1), encoding="utf-8")
                    logger.info("%s fold %d/%d 完成（history 已留痕）", mid, f["fold"], len(folds))
                preds = pd.DataFrame(all_rows)
                preds.to_parquet(OUT_DIR / f"{mid}_preds.parquet", index=False)
                out[mid] = _metrics(preds)
                logger.info("%s：Acc=%.4f MacroF1=%.4f dir_hit=%.4f n=%d", mid,
                            out[mid]["accuracy"], out[mid]["macro_f1"],
                            out[mid]["dir_hit_nonflat_pred"], out[mid]["n"])
    return out


def _acc_by_stock(df: pd.DataFrame) -> pd.Series:
    return df.assign(ok=(df["y_true"] == df["y_pred"]).astype(float)).groupby("asset_code")["ok"].mean()


def _paired_bootstrap(a: pd.DataFrame, b: pd.DataFrame, reps: int = 2000) -> dict:
    """按股票整群自助：a 与 b 逐股准确率之差（a−b）的均值、95% CI、双侧 p。"""
    d = (_acc_by_stock(a) - _acc_by_stock(b)).to_numpy()
    rng = np.random.default_rng(0)
    boots = np.array([rng.choice(d, len(d), replace=True).mean() for _ in range(reps)])
    p = 2 * min((boots <= 0).mean(), (boots >= 0).mean())
    return {"mean_diff": round(float(d.mean()), 4),
            "ci95": [round(float(np.percentile(boots, 2.5)), 4), round(float(np.percentile(boots, 97.5)), 4)],
            "p_boot": round(float(p), 4), "stocks_better": int((d > 0).sum()), "n_stocks": int(len(d))}


def train_final(arch: str, h: int, w, device: str) -> str:
    """用窗口实验选出的配置训练终模型并注册 ACTIVE（model_id = {arch}_h{h}_w{w}y）。

    样本外指标（来自 window_compare.json）一并写入注册中心，前端展示"历史表现"用。
    """
    from ..experiments.run_dl import _train_final
    ds, quotes, X_seq, X_sca, s_idx, scalar_cols = _load_all()
    ds["_d"] = pd.to_datetime(ds["trade_date"])
    ok_seq = ~np.isnan(X_seq[:, -1, 0])
    data_end = ds["_d"].max()
    if w is None:
        train_start, model_id = None, f"{arch}_h{h}"
    else:
        train_start = str((data_end - pd.DateOffset(months=round(w * 12))).date())
        model_id = f"{arch}_h{h}_w{w:g}y"
    extra = {}
    cmp_path = OUT_DIR / "window_compare.json"
    if cmp_path.exists():
        for row in json.loads(cmp_path.read_text(encoding="utf-8")):
            if int(row["h"]) == h and row["window"] == ("full" if w is None else f"{w:g}y"):
                extra = {"accuracy": row["accuracy"], "macro_f1": row["macro_f1"],
                         "dir_hit_nonflat_pred": row.get("dir_hit_nonflat_pred"),
                         "eval_period": f"{DEFAULT_TEST_START} 起半年滚动样本外"}
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT COALESCE(MAX(data_version), 0) FROM index_daily")
        (data_version,) = cur.fetchone()
    return _train_final(arch, ARCH_TYPES[arch], h, ds, X_seq, X_sca, s_idx, ok_seq, scalar_cols,
                       int(data_version), None, device=device, quotes=quotes,
                       train_start=train_start, model_id=model_id, extra_metrics=extra)


def report(archs, horizons, windows) -> None:
    rows = []
    for arch in archs:
        for h in horizons:
            base_path = OUT_DIR / f"{_mid(arch, h, None)}_preds.parquet"
            base = pd.read_parquet(base_path) if base_path.exists() else None
            for w in windows:
                p = OUT_DIR / f"{_mid(arch, h, w)}_preds.parquet"
                if not p.exists():
                    continue
                mt = _metrics(pd.read_parquet(p))
                row = {"h": h, "window": "full" if w is None else f"{w}y",
                       **{k: mt[k] for k in ("accuracy", "macro_f1", "majority_acc",
                                            "dir_hit_nonflat_pred", "pred_flat_share", "n")}}
                if base is not None and w is not None:
                    row.update(_paired_bootstrap(pd.read_parquet(p), base))
                rows.append(row)
    df = pd.DataFrame(rows)
    print(df.sort_values(["h", "window"]).to_string(index=False))
    (OUT_DIR / "window_compare.json").write_text(
        df.to_json(orient="records", force_ascii=False, indent=1), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="训练窗口对照实验")
    p.add_argument("--arch", default="lstm")
    p.add_argument("--horizons", default="1,5")
    p.add_argument("--windows", default="1,2,3,5,full", help="逗号分隔的年数，full=2010 起全历史")
    p.add_argument("--seeds", default="42,7,2026")
    p.add_argument("--test-start", default=DEFAULT_TEST_START)
    p.add_argument("--epoch-limit", type=int, default=None)
    p.add_argument("--device", default=None)
    p.add_argument("--report", action="store_true", help="只汇总已跑结果")
    p.add_argument("--final", action="store_true",
                   help="不跑实验：按 --horizons（取第一个）与 --windows（取第一个）训练终模型并注册 ACTIVE")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    archs = [a.strip() for a in args.arch.split(",") if a.strip() in ARCH_TYPES]
    horizons = [int(x) for x in args.horizons.split(",")]
    windows = [None if x.strip() == "full" else float(x) for x in args.windows.split(",")]
    device = args.device
    if not device:
        import torch
        device = "cuda" if torch.cuda.is_available() else "cpu"
    logger.info("device=%s", device)
    if args.final:
        if not archs or not horizons or not windows:
            logger.error("--final 需要 --arch、--horizons、--windows 各至少一个值")
            return 2
        path = train_final(archs[0], horizons[0], windows[0], device)
        print(json.dumps({"artifact": path}, ensure_ascii=False))
        return 0
    if args.report:
        report(archs, horizons, windows)
        return 0
    seeds = [int(x) for x in args.seeds.split(",")]
    try:
        res = run(archs, horizons, windows, seeds, args.test_start, args.epoch_limit, device)
    except Exception as exc:  # noqa: BLE001
        logger.exception("窗口实验失败: %s", exc)
        return 1
    print(json.dumps({k: {x: v[x] for x in ("accuracy", "macro_f1", "dir_hit_nonflat_pred", "n")}
                      for k, v in res.items()}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
