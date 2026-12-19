"""多空信号回测（方案 3.5 / 7.5：经济显著性——分类准确率 + 经济价值双重说服力）。

协议：
- 信号：每个 as_of_date 对池内全部股票排序，P(UP) 前 10% 等权做多、
  P(DOWN) 前 10% 等权做空（规则基线无连续概率，用 0/1 概率排序退化处理）
- 调仓：每 h 个交易日调仓一次（h=1 即日再平衡），持有期收益 = 未来 h 日
  累计对数收益 y_ret_h（非重叠复合，与预测口径一致）
- 口径：无成本 / 含单边 0.1% 成本（按每次调仓的持仓换手率计费）
- 参照：等权持有全股票池（市场基准）
- 输出：年化收益 / 年化波动 / 夏普 / 最大回撤 / 调仓胜率

前视检查（方案十二-7）：P(UP) 由 as_of 模型输出（特征 ≤t），y_ret 为
t+1..t+h 实现（回测的持有期本身），无未来信息泄漏。

用法：python -m pipeline.experiments.backtest [--models mom_rule,logistic,...]
"""

import argparse
import json
import logging
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .. import config

logger = logging.getLogger("pipeline.backtest")

TOP_Q = 0.10          # 前十分位
COST_ONE_SIDE = 0.001  # 单边成本 0.1%
TRADING_DAYS = 244


def _load_preds(model_id: str) -> pd.DataFrame:
    p = Path(config.ARTIFACT_DIR) / "experiments" / f"{model_id}_preds.parquet"
    if not p.exists():
        raise FileNotFoundError(f"{model_id} 预测明细不存在：{p}（先运行 run_baselines）")
    return pd.read_parquet(p)


def _portfolio_returns(df: pd.DataFrame, h: int) -> pd.Series:
    """多空组合的调仓期收益序列（每 h 个交易日一次）。"""
    d = df.dropna(subset=["y_ret"]).copy()
    d["trade_date"] = pd.to_datetime(d["as_of_date"])
    d = d.sort_values("trade_date")
    dates = sorted(d["trade_date"].unique())
    if not len(dates):
        return pd.Series(dtype=float)
    # 每 h 个交易日调仓一次（按全局交易日表）
    rebalance_dates = set(dates[::h])
    d = d[d["trade_date"].isin(rebalance_dates)]

    rows = []
    prev_long, prev_short = set(), set()
    for dt, g in d.groupby("trade_date"):
        n_top = max(1, int(round(len(g) * TOP_Q)))
        longs = set(g.nlargest(n_top, "prob_up")["asset_code"])
        shorts = set(g.nlargest(n_top, "prob_down")["asset_code"])
        long_ret = g[g["asset_code"].isin(longs)]["y_ret"].mean()
        short_ret = g[g["asset_code"].isin(shorts)]["y_ret"].mean()
        if np.isnan(long_ret) or np.isnan(short_ret):
            continue
        ls = long_ret - short_ret
        # 换手率（多头+空头两侧，各算进出均近似为集合对称差/2）
        turnover = (
            len(longs ^ prev_long) / max(1, len(longs))
            + len(shorts ^ prev_short) / max(1, len(shorts))
        ) / 2
        rows.append({"date": dt, "ls_ret": ls, "long_ret": long_ret,
                     "turnover": turnover})
        prev_long, prev_short = longs, shorts
    out = pd.DataFrame(rows).set_index("date")
    return out


def _stats(rets: pd.Series, periods_per_year: float, cost: float = 0.0,
           turnover: pd.Series | None = None) -> dict:
    """净值统计：非重叠期收益复合年化。"""
    r = rets - (cost * turnover if turnover is not None else 0)
    if not len(r):
        return {}
    nav = (1 + r).cumprod()
    years = len(r) / periods_per_year
    ann_ret = nav.iloc[-1] ** (1 / years) - 1 if years > 0 else np.nan
    ann_vol = r.std(ddof=1) * np.sqrt(periods_per_year)
    sharpe = ann_ret / ann_vol if ann_vol > 0 else np.nan
    max_dd = float((nav / nav.cummax() - 1).min())
    win = float((r > 0).mean())
    return {
        "n_periods": int(len(r)),
        "ann_return": round(float(ann_ret), 4),
        "ann_vol": round(float(ann_vol), 4),
        "sharpe": round(float(sharpe), 3),
        "max_drawdown": round(max_dd, 4),
        "win_rate": round(win, 4),
    }


def run(models: list[str]) -> dict:
    results: dict = {}
    for model_id in models:
        preds = _load_preds(model_id)
        for h, g in preds.groupby("horizon"):
            pf = _portfolio_returns(g, int(h))
            periods_per_year = TRADING_DAYS / h
            key = f"{model_id}|h{h}"
            results[key] = {
                "no_cost": _stats(pf["ls_ret"], periods_per_year),
                "with_cost": _stats(pf["ls_ret"], periods_per_year,
                                    cost=COST_ONE_SIDE, turnover=pf["turnover"]),
                "long_only": _stats(pf["long_ret"], periods_per_year),
            }
            logger.info(
                "%s：无成本 年化%+.2f%% 夏普%.2f 回撤%.2f%%｜含成本 年化%+.2f%% 夏普%.2f",
                key,
                results[key]["no_cost"].get("ann_return", 0) * 100,
                results[key]["no_cost"].get("sharpe", 0),
                results[key]["no_cost"].get("max_drawdown", 0) * 100,
                results[key]["with_cost"].get("ann_return", 0) * 100,
                results[key]["with_cost"].get("sharpe", 0),
            )
    out = {"status": "SUCCESS", "top_q": TOP_Q, "cost_one_side": COST_ONE_SIDE, "results": results}
    path = Path(config.ARTIFACT_DIR) / "experiments" / "backtest.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str))
    logger.info("回测结果: %s", path)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="基线多空信号回测（经济显著性）")
    parser.add_argument("--models", default="mom_rule,ma_rule,logistic,xgb")
    parser.add_argument("--json", dest="json_out", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        results = run([m.strip() for m in args.models.split(",")])
    except Exception as exc:  # noqa: BLE001
        logger.exception("回测失败: %s", exc)
        results = {"status": "FAILED", "error": str(exc)}
    if args.json_out:
        print(json.dumps(results, ensure_ascii=False, indent=2, default=str))
    return 0 if results.get("status") == "SUCCESS" else 1


if __name__ == "__main__":
    sys.exit(main())
