"""推理侧特征构造（与训练共用同一代码路径——规约十二-8 工件一致性）。

对指定股票构造 as_of 最新交易日的模型输入：
    X_seq (1,60,8) / X_scalar (1,d) / stock_idx / as_of_date
复用 builder.build_dataset 与 sequences（单资产子集：目标股票 + HS300）。
"""

import numpy as np
import pandas as pd

from .. import config
from ..features.builder import build_dataset, feature_columns
from ..features.sequences import build_sequences, build_dl_inputs


def infer_sample(asset_code: str, as_of: str | None = None, *,
                 stock_codes: list[str] | None = None, num_stocks: int | None = None) -> dict:
    """构造该股票的模型输入。

    as_of=None：最新交易日样本（常规预测）；
    as_of='YYYY-MM-DD'：该日期（含）之前最后一个有效交易日样本——历史回放，
    特征窗口严格 ≤ as_of（无前视），供"预测 vs 真实"对比验证。
    """
    from ..db import get_conn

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

    if not stock_codes and num_stocks and ind["stock_code"].nunique() != num_stocks:
        raise ValueError("旧模型与当前股票池大小不同，请核对模型版本")
    return latest_sample(asset_code, quotes, ind, stock_codes)


def latest_sample(asset_code, quotes, ind, stock_codes=None):
    """构造单股样本，保留全局嵌入索引，避免为历年每个日期复制完整窗口。"""
    ds = build_dataset(quotes, ind, stock_codes)
    if ds.empty:
        raise ValueError(f"资产 {asset_code} 特征构造为空（历史不足）")
    seqs = build_sequences(quotes)
    scalar_cols = feature_columns(ds)
    ds = ds.tail(1).reset_index(drop=True)
    X_seq, X_sca, s_idx, _ = build_dl_inputs(ds, seqs, scalar_cols)

    if not np.isfinite(X_seq[0, -1, 0]):
        raise ValueError(f"资产 {asset_code} 无完整 60 日窗口")
    row = ds.iloc[0]
    return {
        "X_seq": X_seq,
        "X_scalar": X_sca,
        "stock_idx": s_idx,
        "as_of_date": str(row["trade_date"]),
        "asset_code": asset_code,
    }
