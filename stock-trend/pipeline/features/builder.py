"""特征 v1 构造（方案 6.1，窗口 L=60，可配置）。

输出：逐 (asset_code, trade_date) 样本的长表 DataFrame ——
- 标签（监督目标，含未来信息，仅评估/训练用）：
    y_label_h{k} ∈ {UP, FLAT, DOWN}   自适应阈值 θ=0.5·σ60·√k（σ60 仅用过去 60 个
                                      有效交易日，方案 D2；折内走查口径见 evaluation）
    y_ret_h{k}                        未来 k 个有效交易日累计对数收益
- 特征（严格 ≤ t，无前视）：
    多尺度动量 mom_5/20/60、当日/5日均收益
    波动率 σ20/σ60、σ 比、σ 变化率
    量价：量对数变化5日均、量比（5/60）、量价背离
    技术：MA5/20/60 相对位置、MA5/MA20 交叉、60 日高低点位置、K线实体占比
    市场：HS300 mom5/mom20、HS300 σ20、个股 β60
    制度：近5日涨跌停次数、近20日停牌次数（原始行含占位行上计算）
    标识：stock_id（DL embedding 用）、industry（one-hot 在实验侧做）

停牌处理：特征 rolling 在**有效交易日序列**上计算（停牌日窗口向前顺延，
不引入未来数据，方案 6.1）；停牌次数特征在原始行（含占位行）上计算。
"""

import logging

import numpy as np
import pandas as pd

from .. import config

logger = logging.getLogger(__name__)

LABELS = ("UP", "FLAT", "DOWN")
FEATURE_VERSION = "v1"

_MOM_KS = (5, 20, 60)


def _load_quotes() -> pd.DataFrame:
    from ..db import get_conn

    with get_conn() as conn:
        df = pd.read_sql(
            """
            SELECT asset_code, trade_date, open, high, low, close, volume,
                   log_return, limit_hit, suspended
            FROM index_daily
            ORDER BY asset_code, trade_date
            """,
            conn,
        )
    with get_conn() as conn:
        ind = pd.read_sql(
            "SELECT stock_code, industry FROM stock_dict", conn
        )
    return df, ind


def _market_features(idx: pd.DataFrame) -> pd.DataFrame:
    """HS300 市场因子特征（按日期，全市场共享）。"""
    g = idx.sort_values("trade_date").reset_index(drop=True)
    close = g["close"].astype(float)
    log_ret = g["log_return"].astype(float)
    out = pd.DataFrame({"trade_date": g["trade_date"]})
    log_close = np.log(close)
    out["mkt_mom_5"] = log_close - log_close.shift(5)
    out["mkt_mom_20"] = log_close - log_close.shift(20)
    out["mkt_vol_20"] = log_ret.rolling(20, min_periods=20).std(ddof=1)
    out["mkt_ret_1"] = log_ret
    return out


def build_dataset(quotes: pd.DataFrame, industries: pd.DataFrame,
                  stock_codes: list[str] | None = None) -> pd.DataFrame:
    """构造全样本数据集（含标签与特征 v1）。"""
    idx = quotes[quotes["asset_code"] == config.INDEX_CODE]
    stocks = quotes[quotes["asset_code"] != config.INDEX_CODE].copy()
    mkt = _market_features(idx)

    # 制度标注：原始行（含停牌占位行）上的滚动计数
    stocks["is_limit"] = stocks["limit_hit"].notna().astype(int)
    stocks["limit_cnt_5"] = stocks.groupby("asset_code")["is_limit"].transform(
        lambda s: s.rolling(5, min_periods=1).sum()
    )
    stocks["susp_cnt_20"] = stocks.groupby("asset_code")["suspended"].transform(
        lambda s: s.rolling(20, min_periods=1).sum()
    )

    # 有效交易日序列（停牌日窗口向前顺延：rolling 跳过 NULL close 行）
    valid = stocks[stocks["close"].notna()].copy()
    # 与市场因子按日期对齐（β 计算）
    valid = valid.merge(mkt, on="trade_date", how="left")

    feats = []
    for code, g in valid.groupby("asset_code", sort=True):
        g = g.sort_values("trade_date").copy()
        close = g["close"].astype(float)
        log_close = np.log(close)
        ret = g["log_return"].astype(float)
        log_vol = np.log(g["volume"].astype(float).replace(0, np.nan))

        f = pd.DataFrame({"asset_code": code, "trade_date": g["trade_date"]})

        # ---- 价格/收益：多尺度动量 ----
        for k in _MOM_KS:
            f[f"mom_{k}"] = log_close - log_close.shift(k)
        f["ret_1"] = ret
        f["ret_5_mean"] = ret.rolling(5, min_periods=5).mean()

        # ---- 波动率状态 ----
        f["vol_20"] = ret.rolling(20, min_periods=20).std(ddof=1)
        f["vol_60"] = ret.rolling(60, min_periods=60).std(ddof=1)
        f["vol_ratio_20_60"] = f["vol_20"] / f["vol_60"]
        f["vol_60_chg"] = f["vol_60"] / f["vol_60"].shift(20) - 1

        # ---- 量价 ----
        f["lvol_chg_5_mean"] = log_vol.diff().rolling(5, min_periods=5).mean()
        f["vol_price_ratio"] = log_vol.rolling(5, min_periods=5).mean() - log_vol.rolling(60, min_periods=60).mean()
        price_nh60 = close >= close.rolling(60, min_periods=60).max()
        vol_nh60 = g["volume"].astype(float) >= g["volume"].astype(float).rolling(60, min_periods=60).max()
        f["pv_divergence"] = (price_nh60 & ~vol_nh60).astype(int)

        # ---- 技术形态 ----
        ma5 = close.rolling(5, min_periods=5).mean()
        ma20 = close.rolling(20, min_periods=20).mean()
        ma60 = close.rolling(60, min_periods=60).mean()
        f["pos_ma_5"] = close / ma5 - 1
        f["pos_ma_20"] = close / ma20 - 1
        f["pos_ma_60"] = close / ma60 - 1
        f["ma_cross_5_20"] = ma5 / ma20 - 1
        hi60 = close.rolling(60, min_periods=60).max()
        lo60 = close.rolling(60, min_periods=60).min()
        f["pos_high_60"] = (close - hi60) / hi60
        f["pos_low_60"] = (close - lo60) / lo60
        rng = g["high"].astype(float) - g["low"].astype(float)
        body = (g["close"].astype(float) - g["open"].astype(float)).abs()
        f["body_ratio"] = body / rng.replace(0, np.nan)

        # ---- 市场：个股 β60（rolling cov/var，仅用 ≤t 数据）----
        mkt_ret = g["mkt_ret_1"].astype(float)
        cov = ret.rolling(60, min_periods=60).cov(mkt_ret)
        var = mkt_ret.rolling(60, min_periods=60).var(ddof=1)
        f["beta_60"] = cov / var
        f["mkt_mom_5"] = g["mkt_mom_5"]
        f["mkt_mom_20"] = g["mkt_mom_20"]
        f["mkt_vol_20"] = g["mkt_vol_20"]

        # ---- 标签（含未来信息：监督目标，非特征）----
        sigma_60 = f["vol_60"]
        for h in config.HORIZONS:
            fwd = log_close.shift(-h) - log_close
            theta = config.THRESHOLD_MULT * sigma_60 * np.sqrt(h)
            # 保留标签实际落点。停牌、休市和后续 dropna 都会使行偏移失真。
            f[f"y_date_h{h}"] = pd.to_datetime(g["trade_date"].shift(-h))
            f[f"y_ret_h{h}"] = fwd
            label = pd.Series(pd.NA, index=f.index, dtype="object")
            label[fwd > theta] = "UP"
            label[fwd < -theta] = "DOWN"
            # fwd 有效且 theta 有效 → 未越阈即 FLAT
            both = fwd.notna() & theta.notna()
            label[both & label.isna()] = "FLAT"
            f[f"y_label_h{h}"] = label

        # 制度标注（原始行计数按日期合并回来）
        f = f.merge(
            stocks.loc[stocks["asset_code"] == code, ["trade_date", "limit_cnt_5", "susp_cnt_20"]],
            on="trade_date", how="left",
        )
        feats.append(f)

    ds = pd.concat(feats, ignore_index=True)

    # 行业与 stock_id
    ds = ds.merge(industries.rename(columns={"stock_code": "asset_code"}), on="asset_code", how="left")
    # 单股推理时 ds 只含一个代码，不能基于这个子集重新编码。
    # 旧工件未附股票表，沿用训练时全量代码的字典序。
    codes = stock_codes or sorted(industries["stock_code"].unique())
    ids = pd.Categorical(ds["asset_code"], categories=codes).codes
    if (ids < 0).any():
        raise ValueError("行情包含模型股票表以外的代码")
    ds["stock_id"] = ids.astype("int32")

    # 样本有效性：核心特征（σ60/MA60）就绪的行
    ds = ds.dropna(subset=["vol_60", "pos_ma_60", "beta_60"]).reset_index(drop=True)
    logger.info(
        "数据集：%d 样本 × %d 列（%d 资产，%s~%s）",
        len(ds), len(ds.columns), ds["asset_code"].nunique(),
        ds["trade_date"].min(), ds["trade_date"].max(),
    )
    return ds


def feature_columns(ds: pd.DataFrame) -> list[str]:
    """特征 v1 标量特征列（不含标签/标识/日期/行业）。"""
    exclude = {"_d", "asset_code", "trade_date", "stock_id", "industry",
               "limit_cnt_5", "susp_cnt_20"}
    cols = [c for c in ds.columns if not c.startswith("y_") and c not in exclude]
    # 制度特征归入特征集
    return cols + ["limit_cnt_5", "susp_cnt_20"]


def load_dataset() -> pd.DataFrame:
    """从 MySQL 读取行情并构造数据集（实验脚本入口）。"""
    quotes, ind = _load_quotes()
    return build_dataset(quotes, ind)
