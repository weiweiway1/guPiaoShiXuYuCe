"""推理侧特征构造（与训练共用同一代码路径——规约十二-8 工件一致性）。

对指定股票构造 as_of 最新交易日的模型输入：
    X_seq (1,60,8) / X_scalar (1,d) / stock_idx / as_of_date
复用 builder.build_dataset 与 sequences（单资产子集：目标股票 + HS300）。
"""

import logging

import numpy as np
import pandas as pd

from .. import config
from ..db import get_conn
from ..features.builder import build_dataset, feature_columns
from ..features.sequences import build_sequences, build_dl_inputs


def infer_sample(asset_code: str, as_of: str | None = None) -> dict:
    """构造该股票的模型输入。

    as_of=None：最新交易日样本（常规预测）；
    as_of='YYYY-MM-DD'：该日期（含）之前最后一个有效交易日样本——历史回放，
    特征窗口严格 ≤ as_of（无前视），供"预测 vs 真实"对比验证。
    """
    with get_conn() as conn:
        quotes = pd.read_sql(
            """
            SELECT asset_code, trade_date, open, high, low, close, volume,
                   log_return, limit_hit, suspended
            FROM index_daily
            WHERE asset_code IN (%s, %s)
            ORDER BY asset_code, trade_date
            """,
            conn, params=(asset_code, config.INDEX_CODE),
        )
        ind = pd.read_sql(
            "SELECT stock_code, industry FROM stock_dict", conn
        )
    if quotes.empty or (quotes["asset_code"] == asset_code).sum() == 0:
        raise ValueError(f"资产 {asset_code} 无行情数据")
    if as_of:
        as_date = pd.Timestamp(as_of).date()
        quotes = quotes[pd.to_datetime(quotes["trade_date"]).dt.date <= as_date]
        if quotes.empty or (quotes["asset_code"] == asset_code).sum() == 0:
            raise ValueError(f"资产 {asset_code} 在 {as_of} 前无行情数据")

    # 与训练完全一致的构造路径（单资产子集）
    ds = build_dataset(quotes, ind)
    if ds.empty:
        raise ValueError(f"资产 {asset_code} 特征构造为空（历史不足）")
    seqs = build_sequences(quotes)
    scalar_cols = feature_columns(ds)
    X_seq, X_sca, s_idx, _ = build_dl_inputs(ds, seqs, scalar_cols)

    # 最新有效样本（末行）；X_seq 全 NaN（窗口不完整）时向前找最近有效行
    order = np.arange(len(ds))
    valid = ~np.isnan(X_seq[:, -1, 0])
    if not valid.any():
        raise ValueError(f"资产 {asset_code} 无完整 60 日窗口")
    i = int(order[valid][-1])
    row = ds.iloc[i]
    return {
        "X_seq": X_seq[i:i + 1],
        "X_scalar": X_sca[i:i + 1],
        "stock_idx": s_idx[i:i + 1],
        "as_of_date": str(row["trade_date"]),
        "asset_code": asset_code,
    }
