"""基线 walk-forward 实验（方案 7 / W5-6 验收：基线指标入 experiment_record）。

用法：
    python -m pipeline.experiments.run_baselines            # 全部 4 基线 × 11 折 × 3 horizon
    python -m pipeline.experiments.run_baselines --models mom_rule,ma_rule
    python -m pipeline.experiments.run_baselines --horizons 5   # 只跑主任务 h=5

产出：
- artifact/experiments/{model_id}_preds.parquet   逐折预测明细（DM 复算与论文图）
- artifact/experiments/baseline_dm_matrix.json   基线两两 DM（0-1 损失）
- experiment_record 逐模型即时落库（INSERT 后 commit，硬规约十二-1）
- model_registry 基线注册（INACTIVE，服务化阶段再激活）
"""

import argparse
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from ..evaluation.walkforward import training_masks
from .. import config
from ..db import get_conn
from ..evaluation import generate_folds, FoldScaler, summarize_predictions
from ..evaluation.dm import dm_matrix
from ..features.builder import load_dataset, feature_columns, FEATURE_VERSION
from ..models.baselines import (
    MomRuleBaseline, MaCrossRuleBaseline, LogisticBaseline, XGBoostBaseline,
)

logger = logging.getLogger("pipeline.run_baselines")

SEED = 42
MODEL_CLASSES = {
    "mom_rule": MomRuleBaseline,
    "ma_rule": MaCrossRuleBaseline,
    "logistic": LogisticBaseline,
    "xgb": XGBoostBaseline,
}


def _artifact_dir() -> Path:
    p = Path(config.ARTIFACT_DIR) / "experiments"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _build_feature_matrix(ds: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """行业 one-hot 并入样本表 → 统一特征列（列序固定，与折无关）。

    标量特征列已存在于 ds（builder 输出），此处只新增哑变量列，避免列重复。
    """
    ind_dummies = pd.get_dummies(ds["industry"], prefix="ind", dtype=float)
    scalar_cols = feature_columns(ds)
    return ind_dummies, scalar_cols + list(ind_dummies.columns)


def _market_state_map() -> pd.DataFrame:
    with get_conn() as conn:
        ms = pd.read_sql(
            "SELECT stock_code, trade_date, market_state FROM trend_analysis_daily", conn
        )
    return ms.rename(columns={"stock_code": "asset_code"})


def _insert_experiment(model_id: str, model_type: str, metrics: dict,
                       dm_path: str | None, extra_cfg: dict) -> int:
    """每个模型完成后单独提交，保留已完成的实验。"""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO experiment_record
                (model_id, config_json, data_snapshot_version, feature_version,
                 metrics_json, dm_matrix_path, seed)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                model_id,
                json.dumps(extra_cfg, ensure_ascii=False),
                metrics.get("data_version"),
                FEATURE_VERSION,
                json.dumps(metrics, ensure_ascii=False, default=str),
                dm_path,
                SEED,
            ),
        )
        conn.commit()
        return cur.lastrowid


def _upsert_registry(model_id: str, model_type: str, metrics: dict) -> None:
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO model_registry
                (model_id, model_type, feature_version, window_l, horizons,
                 train_window, metrics_summary, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'INACTIVE') AS new
            ON DUPLICATE KEY UPDATE
                metrics_summary = new.metrics_summary,
                feature_version = new.feature_version
            """,
            (
                model_id, model_type, FEATURE_VERSION, 60,
                ",".join(str(h) for h in config.HORIZONS),
                "expanding 2010~test-2y",
                json.dumps(metrics.get("overall", {}), ensure_ascii=False, default=str),
            ),
        )
        conn.commit()


def run(models: list[str], horizons: list[int]) -> dict:
    ds = load_dataset()
    dummies, feat_cols = _build_feature_matrix(ds)
    ds = pd.concat([ds, dummies], axis=1)
    ms = _market_state_map()
    ds = ds.merge(ms, on=["asset_code", "trade_date"], how="left")

    folds = generate_folds()
    dates = pd.to_datetime(ds["trade_date"])
    ds["_d"] = dates

    with get_conn() as conn:
        (data_version,) = pd.read_sql(
            "SELECT COALESCE(MAX(data_version), 0) AS v FROM index_daily", conn
        )["v"]

    exp_ids: dict[str, int] = {}
    all_preds: dict[str, pd.DataFrame] = {}

    for model_id in models:
        cls = MODEL_CLASSES[model_id]
        model_type = model_id.upper()
        pred_rows: list[dict] = []
        for fold in folds:
            te_mask = (ds["_d"] >= fold.test_start) & (ds["_d"] <= fold.test_end)
            for h in horizons:
                tr_mask, va_mask = training_masks(ds, h, fold)
                label_col = f"y_label_h{h}"
                tr = ds[tr_mask & ds[label_col].notna()].copy()
                te = ds[te_mask & ds[label_col].notna()].copy()
                va = ds[va_mask & ds[label_col].notna()].copy()
                if not len(tr) or not len(te):
                    continue
                tr["y_label"] = tr[label_col]
                te["y_label"] = te[label_col]
                va["y_label"] = va[label_col]

                # 零阈值交易规则读取原始动量和均线差，中心化会改变其符号。
                if model_id not in {"ma_rule", "mom_rule"}:
                    scaler = FoldScaler()
                    tr[feat_cols] = scaler.fit_transform(tr[feat_cols].to_numpy(dtype=float))
                    te[feat_cols] = scaler.transform(te[feat_cols].to_numpy(dtype=float))
                    if len(va):
                        va[feat_cols] = scaler.transform(va[feat_cols].to_numpy(dtype=float))

                model = cls()
                if model_id == "xgb":
                    model.fit(tr, feat_cols, ds_val=va)   # 折内验证段早停
                else:
                    model.fit(tr, feat_cols)
                labels, probs = model.predict(te, feat_cols)

                for i, r in enumerate(te.itertuples()):
                    pred_rows.append({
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
                        "market_state": r.market_state if hasattr(r, "market_state") else None,
                        "y_ret": getattr(r, f"y_ret_h{h}"),
                    })
            logger.info("%s fold %d（test %d）完成，累计 %d 条预测",
                        model_id, fold.fold_id, fold.test_year, len(pred_rows))

        preds = pd.DataFrame(pred_rows)
        all_preds[model_id] = preds
        # 预测明细 Parquet（供 DM 复算与论文图）
        pred_path = _artifact_dir() / f"{model_id}_preds.parquet"
        preds.to_parquet(pred_path, index=False)

        # 汇总指标 + 即时落库
        metrics = summarize_predictions(preds)
        metrics["data_version"] = int(data_version)
        metrics["pred_parquet"] = str(pred_path)
        metrics["n_predictions"] = int(len(preds))
        exp_id = _insert_experiment(model_id, model_type, metrics, None, {
            "protocol": "walk-forward expanding, test 2015-2025",
            "folds": len(folds),
            "horizons": horizons,
            "fold_scaler": "train-only stats",
            "class_weight": "inverse frequency",
        })
        exp_ids[model_id] = exp_id
        _upsert_registry(model_id, model_type, metrics)
        overall = metrics["overall"]
        logger.info(
            "%s：exp#%d Acc=%.4f MacroF1=%.4f（随机 %.3f / 多数类 %s=%.4f）n=%d",
            model_id, exp_id, overall["accuracy"], overall["macro_f1"],
            overall["reference"]["random_acc"], overall["reference"]["majority_label"],
            overall["reference"]["majority_acc"], overall["n"],
        )

    # 基线两两 DM（0-1 损失，逐资产×horizon 切片 + 汇总）
    if len(models) >= 2:
        combined = pd.concat([all_preds[m] for m in models], ignore_index=True)
        dm = dm_matrix(combined, models)
        dm_path = _artifact_dir() / "baseline_dm_matrix.json"
        dm_path.write_text(json.dumps(dm, ensure_ascii=False, indent=1, default=str))
        logger.info("基线 DM 矩阵: %s", dm_path)
        logger.info("DM 汇总: %s", json.dumps(dm["summary"], ensure_ascii=False))

    return {
        "status": "SUCCESS",
        "models": models,
        "horizons": horizons,
        "folds": len(folds),
        "experiment_ids": exp_ids,
        "per_model": {
            m: {
                "exp_id": exp_ids[m],
                "overall": all_preds[m].pipe(lambda p: summarize_predictions(p))["overall"],
            }
            for m in models
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="基线 walk-forward 实验")
    parser.add_argument("--models", default=",".join(MODEL_CLASSES),
                        help="逗号分隔：mom_rule,ma_rule,logistic,xgb")
    parser.add_argument("--horizons", default=",".join(str(h) for h in config.HORIZONS),
                        help="逗号分隔，默认 1,5,10")
    parser.add_argument("--json", dest="json_out", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    models = [m.strip() for m in args.models.split(",") if m.strip() in MODEL_CLASSES]
    horizons = [int(x) for x in args.horizons.split(",")]
    try:
        results = run(models, horizons)
    except Exception as exc:  # noqa: BLE001
        logger.exception("基线实验失败: %s", exc)
        results = {"status": "FAILED", "error": str(exc)}
    if args.json_out:
        print(json.dumps(results, ensure_ascii=False, indent=2, default=str))
    return 0 if results.get("status") == "SUCCESS" else 1


if __name__ == "__main__":
    sys.exit(main())
