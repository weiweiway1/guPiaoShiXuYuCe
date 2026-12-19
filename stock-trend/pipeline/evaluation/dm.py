"""Diebold-Mariano 检验（方案 3.5 / 7.4）：模型两两趋势三分类精度差异的显著性。

与 cny-yield 回归口径不同：本实现损失取 **0-1 损失**（分类错误指示函数）——
    d_t = I(pred1_t != true_t) − I(pred2_t != true_t)
DM(1995)：对 d_t 做 HAC（Newey-West，滞后 h−1）修正的 t 检验 + Harvey
一致性小样本调整。h 步预测错误的自相关由构造引起（重叠窗口）。

切片：逐 (asset_code, horizon) 序列做两两检验 + 汇总胜次/显著次数
（方案 7.4：逐（股票×horizon）切片 + 汇总）。
"""

import numpy as np
import pandas as pd
from scipy import stats


def dm_test_loss(loss_diff: np.ndarray, horizon: int) -> dict:
    """0-1 损失差的 DM 检验。loss_diff = L1_t − L2_t（>0 表示模型 1 更差）。"""
    d = np.asarray(loss_diff, dtype=float)
    d = d[~np.isnan(d)]
    n = len(d)
    if n < 10:
        return {"t": float("nan"), "p": float("nan"), "mean_loss_diff": float("nan"), "n": int(n)}

    dbar = float(d.mean())
    lag = max(horizon - 1, 0)
    dc = d - dbar
    gamma = float(np.dot(dc, dc) / n)  # k=0
    for k in range(1, lag + 1):
        if k >= n:
            break
        cov = float(np.dot(dc[k:], dc[:-k]) / n)
        gamma += 2.0 * (1.0 - k / horizon) * cov
    se = np.sqrt(max(gamma, 1e-18) / n)
    t_stat = dbar / se
    # Harvey 小样本一致性调整（DM 1995 附注）
    h_adj = np.sqrt((n + 1 - 2 * horizon + horizon * (horizon - 1) / n) / n) if horizon > 1 else 1.0
    t_stat = t_stat * h_adj
    p = float(2.0 * (1.0 - stats.norm.cdf(abs(t_stat))))
    return {"t": round(t_stat, 3), "p": round(p, 4), "mean_loss_diff": round(dbar, 6), "n": int(n)}


def dm_matrix(pred_df: pd.DataFrame, model_ids: list[str]) -> dict:
    """按 (asset_code, horizon) 做模型两两 0-1 损失 DM 检验。

    pred_df 列：[model_id, asset_code, horizon, as_of_date, y_true, y_pred]
    约定：m1_vs_m2 的 mean_loss_diff<0 ⇒ m1（前者）0-1 损失更小 ⇒ 更准。
    """
    results: dict = {}
    pairs = [(a, b) for i, a in enumerate(model_ids) for b in model_ids[i + 1:]]
    pair_totals = {p: 0 for p in pairs}
    win_counts = {p: 0 for p in pairs}
    significant = {p: 0 for p in pairs}

    for (asset, h), g in pred_df.groupby(["asset_code", "horizon"]):
        key = f"{asset}|{h}"
        results[key] = {}
        piv = {m: gg.sort_values("as_of_date") for m, gg in g.groupby("model_id")}
        for a, b in pairs:
            if a not in piv or b not in piv:
                continue
            merged = piv[a][["as_of_date", "y_true", "y_pred"]].merge(
                piv[b][["as_of_date", "y_pred"]], on="as_of_date", suffixes=("_a", "_b")
            )
            if len(merged) < 10:
                continue
            l1 = (merged["y_pred_a"] != merged["y_true"]).astype(float).to_numpy()
            l2 = (merged["y_pred_b"] != merged["y_true"]).astype(float).to_numpy()
            r = dm_test_loss(l1 - l2, int(h))
            results[key][f"{a}_vs_{b}"] = r
            pair_totals[(a, b)] += 1
            if r["mean_loss_diff"] < 0:
                win_counts[(a, b)] += 1
            if r["p"] < 0.05:
                significant[(a, b)] += 1

    summary = {
        f"{a}_vs_{b}": {
            "tests": pair_totals[(a, b)],
            "m1_win_count": win_counts[(a, b)],
            "m2_win_count": pair_totals[(a, b)] - win_counts[(a, b)],
            "m2_significant_wins": significant[(a, b)],
            "note": "mean_loss_diff<0 ⇒ m1 更准；m2_significant_wins = m2 以 p<0.05 显著胜 m1 的切片数",
        }
        for (a, b) in pairs
    }
    return {"per_slice": results, "summary": summary}
