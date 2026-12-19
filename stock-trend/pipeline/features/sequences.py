"""DL 序列输入构造（方案 6.1/6.2：窗口 L=60，股票 embedding 拼接每时间步）。

每个 (asset, t) 样本：
- X_seq   (60, d_seq)：有效交易日序列上的窗口特征（含 t，不含未来）
- X_scalar (d_sca, )：builder 特征 v1 标量列（不含行业哑变量——与 embedding 冗余）
- stock_idx：股票 id（0..31，embedding 输入）

序列特征 d_seq=8（每时间步，在有效交易日序列上滚动计算）：
    ret      日对数收益
    lvol     成交量对数变化
    pos5     close/MA5−1
    pos20    close/MA20−1
    vol20    20 日滚动 σ
    rng      (high−low)/close
    body     (close−open)/(high−low)
    mkt_ret  HS300 当日对数收益（按日期广播）
"""

import logging

import numpy as np
import pandas as pd

from .. import config
from ..db import get_conn

logger = logging.getLogger(__name__)

SEQ_FEATURES = ("ret", "lvol", "pos5", "pos20", "vol20", "rng", "body", "mkt_ret")
SEQ_WINDOW = 60


def _seq_matrix(g: pd.DataFrame, mkt_ret_map: dict) -> pd.DataFrame:
    """单个资产有效日序列上的序列特征矩阵（行=有效交易日）。"""
    g = g.sort_values("trade_date").reset_index(drop=True)
    close = g["close"].astype(float)
    high = g["high"].astype(float)
    low = g["low"].astype(float)
    o = g["open"].astype(float)
    vol = g["volume"].astype(float).replace(0, np.nan)
    ret = g["log_return"].astype(float)
    ma5 = close.rolling(5, min_periods=5).mean()
    ma20 = close.rolling(20, min_periods=20).mean()
    rng = (high - low) / close
    out = pd.DataFrame({
        "ret": ret,
        "lvol": np.log(vol).diff(),
        "pos5": close / ma5 - 1,
        "pos20": close / ma20 - 1,
        "vol20": ret.rolling(20, min_periods=20).std(ddof=1),
        "rng": rng,
        "body": (close - o) / (high - low).replace(0, np.nan),
        "mkt_ret": g["trade_date"].map(mkt_ret_map).astype(float),
    })
    out["trade_date"] = g["trade_date"]
    return out


def build_sequences(quotes: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """全部资产的序列特征矩阵（在有效交易日序列上）。返回 {asset_code: df}。"""
    idx = quotes[quotes["asset_code"] == config.INDEX_CODE].sort_values("trade_date")
    mkt_ret_map = dict(zip(idx["trade_date"], idx["log_return"].astype(float)))
    out: dict[str, pd.DataFrame] = {}
    stocks = quotes[quotes["asset_code"] != config.INDEX_CODE]
    for code, g in stocks.groupby("asset_code", sort=True):
        valid = g[g["close"].notna()]
        out[code] = _seq_matrix(valid, mkt_ret_map)
    return out


def build_dl_inputs(ds: pd.DataFrame, seqs: dict[str, pd.DataFrame],
                    scalar_cols: list[str]) -> tuple[np.ndarray, np.ndarray, np.ndarray, pd.Index]:
    """对齐样本：X_seq (n,60,d_seq)、X_scalar (n,d_sca)、stock_idx (n,)、样本索引。

    窗口 = 该资产有效日序列上以样本 trade_date 结尾的 60 步（含 t）。
    """
    from numpy.lib.stride_tricks import sliding_window_view

    n = len(ds)
    d_seq = len(SEQ_FEATURES)
    X_seq = np.full((n, SEQ_WINDOW, d_seq), np.nan, dtype=np.float32)
    X_scalar = ds[scalar_cols].to_numpy(dtype=np.float32)
    stock_idx = ds["stock_id"].to_numpy(dtype=np.int64)

    for code, g in ds.groupby("asset_code", sort=False):
        M = seqs[code][list(SEQ_FEATURES)].to_numpy(dtype=np.float32)
        if len(M) < SEQ_WINDOW:
            continue
        windows = sliding_window_view(M, SEQ_WINDOW, axis=0)  # (T-59, d_seq, 60)
        windows = np.ascontiguousarray(windows.transpose(0, 2, 1))  # (T-59, 60, d_seq)
        win_dates = seqs[code]["trade_date"].iloc[SEQ_WINDOW - 1:].to_numpy()
        date2win = {d: i for i, d in enumerate(win_dates)}
        for row_i, d in zip(g.index, g["trade_date"]):
            w = date2win.get(d)
            if w is not None:
                X_seq[row_i] = windows[w]

    ok = ~np.isnan(X_seq[:, -1, 0])
    logger.info(
        "DL 输入：%d 样本，X_seq %s，有效窗口 %.1f%%",
        n, X_seq.shape, 100 * ok.mean(),
    )
    return X_seq, X_scalar, stock_idx, ds.index
