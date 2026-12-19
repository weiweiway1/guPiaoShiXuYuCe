"""典型化事实校验（方案 3.2 / W4 验收：动量/反转效应存在性的量化证据）。

从 trend_analysis_daily + index_daily 出发，逐项检验并输出证据（供论文与答辩）：

1. 短期反转：过去 5 日收益五分位分组 → 未来 5 日收益的分组均值差 + t 检验
2. 中期动量：过去 60 日收益五分位分组 → 未来 20 日收益的分组均值差 + t 检验
3. 量价关系：成交量变化率与同期/未来收益的相关性（领先性）
4. 涨跌停延续效应：触板日次日的条件收益分布 vs 无条件分布

用法：python -m pipeline.experiments.stylized_facts [--json]
"""

import argparse
import json
import logging
import sys
from datetime import date

import numpy as np
import pandas as pd
from scipy import stats

from .. import db

logger = logging.getLogger("pipeline.stylized_facts")


def _load() -> tuple[pd.DataFrame, pd.DataFrame]:
    with db.get_conn() as conn:
        quotes = pd.read_sql(
            """
            SELECT asset_code, trade_date, volume, log_return, limit_hit
            FROM index_daily WHERE asset_code != 'HS300' AND suspended = 0
            ORDER BY asset_code, trade_date
            """,
            conn,
        )
        ana = pd.read_sql(
            """
            SELECT stock_code, trade_date, mom_5, mom_60, sigma_60
            FROM trend_analysis_daily
            """,
            conn,
        )
    ana = ana.rename(columns={"stock_code": "asset_code"})
    df = quotes.merge(ana, on=["asset_code", "trade_date"], how="inner")
    return quotes, df


def _future_return(df: pd.DataFrame, h: int) -> pd.Series:
    """未来 h 个有效交易日的累计对数收益（按资产分组，严格未来窗口 t+1..t+h）。"""
    return df.groupby("asset_code")["log_return"].transform(
        lambda s: s.rolling(h, min_periods=h).sum().shift(-h)
    )


def _quintile_test(df: pd.DataFrame, mom_col: str, h: int, name: str) -> dict:
    """分组均值差 + Welch t 检验（最高组 vs 最低组的未来收益）。"""
    d = df.dropna(subset=[mom_col]).copy()
    d["fwd"] = _future_return(d, h)
    d = d.dropna(subset=["fwd"])
    d["q"] = pd.qcut(d[mom_col], 5, labels=["Q1", "Q2", "Q3", "Q4", "Q5"], duplicates="drop")
    means = d.groupby("q", observed=True)["fwd"].mean()
    n = d.groupby("q", observed=True)["fwd"].size()
    hi, lo = d[d["q"] == "Q5"]["fwd"], d[d["q"] == "Q1"]["fwd"]
    t, p = stats.ttest_ind(hi, lo, equal_var=False)
    result = {
        "effect": name,
        "horizon": h,
        "n_q1_q5": int(len(lo) + len(hi)),
        "mean_fwd_Q1_low": float(means.get("Q1", np.nan)),
        "mean_fwd_Q5_high": float(means.get("Q5", np.nan)),
        "diff_Q5_minus_Q1": float(means.get("Q5", np.nan) - means.get("Q1", np.nan)),
        "t_stat": float(t),
        "p_value": float(p),
        "group_means": {str(k): float(v) for k, v in means.items()},
        "group_n": {str(k): int(v) for k, v in n.items()},
    }
    verdict = "显著" if p < 0.05 else "不显著"
    direction = ("Q5>Q1（动量）" if result["diff_Q5_minus_Q1"] > 0 else "Q5<Q1（反转）")
    logger.info(
        "%s：未来%d日收益 Q5−Q1 = %+.4f（t=%.2f, p=%.4g，%s，%s）",
        name, h, result["diff_Q5_minus_Q1"], t, p, verdict, direction,
    )
    return result


def _volume_price(df: pd.DataFrame) -> dict:
    """量价关系：成交量变化率与当期/未来收益的横截面相关。"""
    d = df.sort_values(["asset_code", "trade_date"]).copy()
    d["vol_chg"] = d.groupby("asset_code")["volume"].transform(lambda s: np.log(s.replace(0, np.nan)).diff())
    d["ret"] = d["log_return"]
    d["fwd5"] = _future_return(d, 5)
    corr_now = d[["vol_chg", "ret"]].dropna().corr().iloc[0, 1]
    corr_fwd = d[["vol_chg", "fwd5"]].dropna().corr().iloc[0, 1]
    logger.info("量价相关：log量变化 vs 当日收益 r=%.4f；vs 未来5日收益 r=%.4f", corr_now, corr_fwd)
    return {"corr_volume_return_same_day": float(corr_now), "corr_volume_fwd5": float(corr_fwd)}


def _limit_effect(quotes: pd.DataFrame) -> dict:
    """涨跌停次日条件收益 vs 无条件。"""
    d = quotes.dropna(subset=["log_return"]).sort_values(["asset_code", "trade_date"]).copy()
    d["next_ret"] = d.groupby("asset_code")["log_return"].shift(-1)
    base = d["next_ret"].dropna()
    up = d[d["limit_hit"].isin(["LIMIT_UP", "ONE_WORD_UP"])]["next_ret"].dropna()
    down = d[d["limit_hit"].isin(["LIMIT_DOWN", "ONE_WORD_DOWN"])]["next_ret"].dropna()
    result = {
        "unconditional_next_day_mean": float(base.mean()),
        "after_limit_up_n": int(len(up)),
        "after_limit_up_mean": float(up.mean()) if len(up) else None,
        "after_limit_down_n": int(len(down)),
        "after_limit_down_mean": float(down.mean()) if len(down) else None,
    }
    if len(up) >= 30:
        t, p = stats.ttest_ind(up, base, equal_var=False)
        result["after_limit_up_t_p"] = [float(t), float(p)]
    if len(down) >= 30:
        t, p = stats.ttest_ind(down, base, equal_var=False)
        result["after_limit_down_t_p"] = [float(t), float(p)]
    logger.info(
        "涨跌停效应：无条件次日均值 %+.4f；涨停后 %+.4f（n=%d）；跌停后 %+.4f（n=%d）",
        result["unconditional_next_day_mean"], result["after_limit_up_mean"] or 0,
        len(up), result["after_limit_down_mean"] or 0, len(down),
    )
    return result


def run(trigger_by: str = "cli") -> dict:
    quotes, df = _load()
    if df.empty:
        return {"status": "FAILED", "error": "trend_analysis_daily 为空，先运行 python -m pipeline.analysis"}
    logger.info("样本 %d 行（%d 资产）", len(df), df["asset_code"].nunique())
    results = {
        "status": "SUCCESS",
        "sample_rows": int(len(df)),
        "sample_assets": int(df["asset_code"].nunique()),
        "as_of": str(date.today()),
        "short_term_reversal": _quintile_test(df, "mom_5", 5, "短期反转（mom5→fwd5）"),
        "medium_term_momentum": _quintile_test(df, "mom_60", 20, "中期动量（mom60→fwd20）"),
        "volume_price": _volume_price(df),
        "limit_effect": _limit_effect(quotes),
    }
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="典型化事实校验（动量/反转/量价/涨跌停）")
    parser.add_argument("--json", dest="json_out", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    results = run()
    if args.json_out:
        print(json.dumps(results, ensure_ascii=False, indent=2, default=str))
    return 0 if results.get("status") == "SUCCESS" else 1


if __name__ == "__main__":
    sys.exit(main())
