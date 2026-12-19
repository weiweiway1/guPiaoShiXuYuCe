"""趋势分析预计算（方案 5.1 trend_analysis_daily，W4 M2）。

每 (股票, 交易日) 一行：
- sigma_60     近 60 个有效交易日的日对数收益标准差（自适应阈值基数）
- trend_label  当日**实现**趋势（h=5 口径：未来第 5 个有效交易日累计对数收益
               r 与 θ=0.5·σ60·√5 比较；r>+θ UP、r<−θ DOWN、其间 FLAT）。
               注意：这是含未来信息的"实现标签"，供统计/可视化/论文使用；
               训练特征侧严禁直接引用（特征工程自行构造严格滞后特征）
- mom_5/20/60  过去 5/20/60 个有效交易日累计对数收益（多尺度动量，无前视）
- vol_state    σ60 在该股 σ60 历史序列（expanding，无前视）的经验分位：
               <1/3 LOW，≥2/3 HIGH，其间 MID
- market_state HS300 过去 22 日累计对数收益在其历史（expanding，无前视）经验
               分位：<30% BEAR，>70% BULL，其间 SIDE

run_analysis() 全表重算（幂等），供 jobs 更新链与 CLI 调用。
"""

import argparse
import json
import logging
import sys

import numpy as np
import pandas as pd

from . import config, db
from .db import get_conn

logger = logging.getLogger("pipeline.analysis")

TREND_UP = "UP"
TREND_DOWN = "DOWN"
TREND_FLAT = "FLAT"

SIGMA_WINDOW = config.SIGMA_WINDOW          # 60
THRESHOLD_MULT = config.THRESHOLD_MULT      # 0.5
HORIZON = config.MAIN_HORIZON               # 5（实现趋势口径）
MARKET_LOOKBACK = 22                        # 市场状态：过去 22 日收益
MARKET_BEAR_Q = 0.30
MARKET_BULL_Q = 0.70

# 市场状态在 MySQL 中存英文枚举（BULL/BEAR/SIDE），前端展示时映射中文
MARKET_STATE_CN = {"BULL": "牛", "BEAR": "熊", "SIDE": "震荡"}


def _expanding_quantile_rank(series: pd.Series) -> pd.Series:
    """每个时点的值在截至当日的历史序列中的分位（0~1，无前视）。首点为 0.5。"""
    values = series.to_numpy(dtype=float)
    n = len(values)
    out = np.empty(n)
    sorted_hist: list[float] = []
    for i in range(n):
        v = values[i]
        if np.isnan(v):
            out[i] = np.nan
            continue
        if sorted_hist:
            pos = np.searchsorted(sorted_hist, v)
            out[i] = pos / len(sorted_hist)
        else:
            out[i] = 0.5
        sorted_hist.insert(np.searchsorted(sorted_hist, v), v)
    return pd.Series(out, index=series.index)


def compute_analysis(df: pd.DataFrame) -> pd.DataFrame:
    """单资产分析预计算。df: trade_date/close/log_return 升序（停牌行 close 为 NULL）。

    返回列：trade_date, sigma_60, trend_label, mom_5, mom_20, mom_60, vol_state
    """
    out = pd.DataFrame({"trade_date": df["trade_date"]})
    close = df["close"].astype(float)
    log_ret = df["log_return"].astype(float)

    # 有效交易日（非停牌）的 close/log_return：动量与 σ 在有效序列上滚动
    valid_mask = close.notna()
    close_v = close[valid_mask]
    ret_v = log_ret[valid_mask]

    # σ60：有效日对数收益的 60 日滚动标准差（ddof=1）
    sigma_v = ret_v.rolling(SIGMA_WINDOW, min_periods=SIGMA_WINDOW).std(ddof=1)

    # 动量：过去 k 个有效交易日累计对数收益
    mom = {}
    for k in (5, 20, 60):
        mom[k] = np.log(close_v) - np.log(close_v).shift(k)

    # 实现趋势（h=5）：未来第 5 个有效交易日收盘的累计对数收益 vs 自适应阈值
    log_close_v = np.log(close_v)
    fwd = log_close_v.shift(-HORIZON) - log_close_v
    theta = THRESHOLD_MULT * sigma_v * np.sqrt(HORIZON)
    label_v = pd.Series(TREND_FLAT, index=fwd.index)
    label_v[fwd > theta] = TREND_UP
    label_v[fwd < -theta] = TREND_DOWN
    label_v[fwd.isna() | theta.isna()] = np.nan

    # 映射回原始行（停牌行值为 NULL）
    def _expand(s_v: pd.Series) -> pd.Series:
        s = pd.Series(np.nan, index=df.index)
        s.loc[valid_mask] = s_v
        return s

    out["sigma_60"] = _expand(sigma_v)
    out["mom_5"] = _expand(mom[5])
    out["mom_20"] = _expand(mom[20])
    out["mom_60"] = _expand(mom[60])
    out["trend_label"] = _expand(label_v)

    # vol_state：σ60 的 expanding 分位（该股自身历史，无前视）
    q = _expand(_expanding_quantile_rank(sigma_v))
    out["vol_state"] = np.where(
        out["sigma_60"].isna(), None,
        np.where(q < 1 / 3, "LOW", np.where(q >= 2 / 3, "HIGH", "MID")),
    )
    return out


def compute_market_state(index_df: pd.DataFrame) -> pd.Series:
    """HS300 过去 22 日累计对数收益的 expanding 分位 → 市场状态（全市场共享，按日期）。"""
    index_df = index_df.sort_values("trade_date").reset_index(drop=True)
    close = index_df["close"].astype(float)
    lookback = np.log(close) - np.log(close).shift(MARKET_LOOKBACK)
    q = _expanding_quantile_rank(lookback)
    state = pd.Series("SIDE", index=index_df.index)
    state[q < MARKET_BEAR_Q] = "BEAR"
    state[q > MARKET_BULL_Q] = "BULL"
    state[lookback.isna()] = None
    return pd.Series(state.values, index=index_df["trade_date"])


def run_analysis(trigger_by: str = "cli") -> dict:
    """全表重算 trend_analysis_daily（幂等）。逐资产即时 commit。"""
    task_id = db.start_task("ANALYSIS", trigger_by)
    try:
        with get_conn() as conn:
            quotes = pd.read_sql(
                """
                SELECT asset_code, trade_date, close, log_return
                FROM index_daily
                WHERE suspended = 0 OR close IS NOT NULL
                ORDER BY asset_code, trade_date
                """,
                conn,
            )
        if quotes.empty:
            raise RuntimeError("index_daily 无数据，先执行回补")

        with get_conn() as conn:
            data_version = pd.read_sql(
                "SELECT COALESCE(MAX(data_version), 0) AS v FROM index_daily", conn
            )["v"].iloc[0]

        # 市场状态（全市场按日期共享）
        idx = quotes[quotes["asset_code"] == config.INDEX_CODE]
        if idx.empty:
            raise RuntimeError(f"缺少市场因子 {config.INDEX_CODE}")
        market_state = compute_market_state(idx)
        market_map = market_state.to_dict()

        stocks = quotes[quotes["asset_code"] != config.INDEX_CODE]
        stock_codes = sorted(stocks["asset_code"].unique())
        upsert_sql = """
            INSERT INTO trend_analysis_daily
                (stock_code, trade_date, sigma_60, trend_label, mom_5, mom_20, mom_60,
                 vol_state, market_state, data_version)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) AS new
            ON DUPLICATE KEY UPDATE
                sigma_60 = new.sigma_60, trend_label = new.trend_label,
                mom_5 = new.mom_5, mom_20 = new.mom_20, mom_60 = new.mom_60,
                vol_state = new.vol_state, market_state = new.market_state,
                data_version = new.data_version
        """
        total = 0
        label_counts: dict[str, int] = {}
        with get_conn() as conn, conn.cursor() as cur:
            for code in stock_codes:
                g = stocks[stocks["asset_code"] == code].reset_index(drop=True)
                ana = compute_analysis(g)
                rows = []
                for r in ana.itertuples():
                    ms = market_map.get(r.trade_date)
                    if getattr(r, "trend_label") is not None and not pd.isna(getattr(r, "trend_label")):
                        label_counts[r.trend_label] = label_counts.get(r.trend_label, 0) + 1
                    rows.append((
                        code, r.trade_date,
                        None if pd.isna(r.sigma_60) else round(float(r.sigma_60), 8),
                        None if pd.isna(getattr(r, "trend_label")) else getattr(r, "trend_label"),
                        None if pd.isna(r.mom_5) else round(float(r.mom_5), 8),
                        None if pd.isna(r.mom_20) else round(float(r.mom_20), 8),
                        None if pd.isna(r.mom_60) else round(float(r.mom_60), 8),
                        None if r.vol_state is None or (isinstance(r.vol_state, float) and pd.isna(r.vol_state)) else r.vol_state,
                        ms, int(data_version),
                    ))
                cur.executemany(upsert_sql, rows)   # 逐资产即时 commit（硬规约）
                conn.commit()
                total += len(rows)
                logger.info("trend_analysis %s: %d 行", code, len(rows))

        summary = {
            "task_id": task_id,
            "status": "SUCCESS",
            "stocks": len(stock_codes),
            "rows": total,
            "label_distribution": label_counts,
        }
        db.finish_task(task_id, "SUCCESS", json.dumps(label_counts, ensure_ascii=False))
        logger.info("分析任务 #%s 完成：%s", task_id, summary)
        return summary
    except Exception as exc:  # noqa: BLE001
        db.finish_task(task_id, "FAILED", str(exc))
        logger.exception("分析任务 #%s 失败: %s", task_id, exc)
        return {"task_id": task_id, "status": "FAILED", "error": str(exc)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="趋势分析预计算（trend_analysis_daily 全表重算）")
    parser.add_argument("--json", dest="json_out", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    summary = run_analysis(trigger_by="cli")
    if args.json_out:
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    else:
        print(f"任务 #{summary['task_id']} {summary['status']}: {summary.get('rows', '?')} 行")
    return 0 if summary["status"] == "SUCCESS" else 1


if __name__ == "__main__":
    sys.exit(main())
