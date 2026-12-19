"""分类评估指标（方案 3.5 / 7.3）。

主指标：趋势三分类 Accuracy 与 Macro-F1——必须对照两个参照系报告：
    random    = 1/3（33.3%）
    majority  = 测试段多数类占比（"全预测 FLAT"退化解直接被对照暴露）
分类报告：UP/DOWN/FLAT 各类查全率（趋势识别系统最怕全预测震荡，
Macro-F1 与分类报告共同惩罚此类解，方案规约十二-6）。
"""

import numpy as np
import pandas as pd

LABELS = ("UP", "FLAT", "DOWN")


def _confusion(y_true: np.ndarray, y_pred: np.ndarray) -> pd.DataFrame:
    idx = {lab: i for i, lab in enumerate(LABELS)}
    m = np.zeros((len(LABELS), len(LABELS)), dtype=int)
    for t, p in zip(y_true, y_pred):
        if t in idx and p in idx:
            m[idx[t], idx[p]] += 1
    return pd.DataFrame(m, index=list(LABELS), columns=list(LABELS))


def classification_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    """Accuracy / Macro-F1 / 各类 precision-recall-f1 / 参照系。"""
    y_true = np.asarray(y_true, dtype=object)
    y_pred = np.asarray(y_pred, dtype=object)
    n = len(y_true)
    if n == 0:
        return {"n": 0}

    cm = _confusion(y_true, y_pred)
    support = cm.sum(axis=1)
    pred_total = cm.sum(axis=0)
    recall = np.diag(cm) / np.where(support == 0, 1, support)
    precision = np.diag(cm) / np.where(pred_total == 0, 1, pred_total)
    f1 = np.where(
        (precision + recall) > 0, 2 * precision * recall / (precision + recall), 0.0
    )
    accuracy = float(np.trace(cm.values) / n)
    valid = support > 0
    macro_f1 = float(f1[valid].mean())

    # 参照系
    random_acc = 1.0 / 3.0
    majority_label = str(cm.index[np.argmax(support)])
    majority_acc = float(support.max() / n) if n else 0.0

    return {
        "n": int(n),
        "accuracy": round(accuracy, 4),
        "macro_f1": round(macro_f1, 4),
        "per_class": {
            lab: {
                "precision": round(float(precision[i]), 4),
                "recall": round(float(recall[i]), 4),
                "f1": round(float(f1[i]), 4),
                "support": int(support.iloc[i]),
            }
            for i, lab in enumerate(LABELS)
        },
        "reference": {
            "random_acc": round(random_acc, 4),
            "majority_label": majority_label,
            "majority_acc": round(majority_acc, 4),
        },
        # 行=真实，列=预测
        "confusion_matrix": cm.to_dict(orient="index"),
    }


def summarize_predictions(pred_df: pd.DataFrame) -> dict:
    """总体 + 分 horizon / 分市场状态 / 分折 / 分真实类别指标。

    pred_df 各行 = 一次预测：列
      [model_id, fold, as_of_date(trade_date), asset_code, horizon,
       y_true, y_pred, market_state]
    """
    out: dict = {"overall": classification_metrics(pred_df["y_true"].to_numpy(), pred_df["y_pred"].to_numpy())}
    out["by_horizon"] = {
        str(h): classification_metrics(g["y_true"].to_numpy(), g["y_pred"].to_numpy())
        for h, g in pred_df.groupby("horizon")
    }
    if "market_state" in pred_df.columns:
        out["by_market_state"] = {
            str(s): classification_metrics(g["y_true"].to_numpy(), g["y_pred"].to_numpy())
            for s, g in pred_df.dropna(subset=["market_state"]).groupby("market_state")
        }
    out["by_fold"] = {
        str(f): classification_metrics(g["y_true"].to_numpy(), g["y_pred"].to_numpy())
        for f, g in pred_df.groupby("fold")
    }
    return out
