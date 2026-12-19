"""质量校验（方案 5.2 三层，自 cny-yield 治理设计迁移）。

点级（拉取批次内）：
- OHLC 域：价格 ≤0、low>high、open/close 越出 [low,high] → ERROR（该行剔除）
- |log_return| > 11% 且非涨停/跌停标注日 → ERROR（主板 ±10% 约束下超阈必为错误数据）
- 批次内重复（trade_date）

日级（交易日历对照）：
- 上市后交易日历缺失（源未返回且未生成停牌占位）→ WARN
- 停牌日 → WARN（已标 suspended=1，不删行）

变动级（落库后，基于库内 log_return）：
- 只作用于本次任务新入库的行（data_version 限定）——人工复核豁免的
  历史极端行情（真实涨跌停/复牌跳空）不因例行更新被反复删除（钱荒事故教训）
- |log_return| ≥ 11% 且 limit_hit IS NULL → ERROR（删除待复核，--allow-extreme 豁免）
"""

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from datetime import date

import pandas as pd

from .base import QUOTE_COLUMNS

logger = logging.getLogger(__name__)

# 点级/变动级共用阈值：|log_return| > 11% 且非触板日 = 数据错误
# （主板 ±10% 涨跌停上限内合法；创业板 ±20% 的极端日必带 limit_hit 标注）
RETURN_ERROR_ABS = 0.11


class Severity(str, Enum):
    INFO = "INFO"
    WARN = "WARN"    # 可入库，人工复核
    ERROR = "ERROR"  # 该行跳过不入库 / 删除待复核


@dataclass
class Issue:
    check: str
    severity: Severity
    message: str

    def to_dict(self) -> dict:
        return {"check": self.check, "severity": self.severity.value, "message": self.message}


@dataclass
class QualityReport:
    issues: list[Issue] = field(default_factory=list)

    @property
    def has_error(self) -> bool:
        return any(i.severity == Severity.ERROR for i in self.issues)

    @property
    def has_warn(self) -> bool:
        return any(i.severity == Severity.WARN for i in self.issues)

    def add(self, check: str, severity: Severity, message: str) -> None:
        self.issues.append(Issue(check=check, severity=severity, message=message))

    def to_dict(self) -> dict:
        return {"passed": not self.has_error, "issues": [i.to_dict() for i in self.issues]}

    def summary(self) -> str:
        errs = sum(1 for i in self.issues if i.severity == Severity.ERROR)
        warns = sum(1 for i in self.issues if i.severity == Severity.WARN)
        return f"ERROR={errs} WARN={warns}"


def check_quotes(df: pd.DataFrame, asset_code: str) -> tuple[QualityReport, pd.DataFrame]:
    """点级检查（拉取批次内）。返回 (report, 清洗后的 DataFrame)。

    ERROR 行剔除；重复日期取首次出现。
    """
    rep = QualityReport()
    if df.empty:
        rep.add("empty", Severity.WARN, f"{asset_code} 本批次无数据")
        return rep, df

    out = df.copy()

    # 1) 重复日期
    dups = out["trade_date"].duplicated().sum()
    if dups:
        rep.add("duplicate", Severity.WARN, f"{asset_code} 批次内重复 {dups} 行（取首次）")
        out = out.drop_duplicates(subset="trade_date", keep="first")

    # 2) OHLC 域（跳过停牌占位行）
    valid = out[out["suspended"] == 0]
    bad_mask = (
        (valid[["open", "high", "low", "close"]] <= 0).any(axis=1)
        | (valid["low"] > valid["high"])
        | (valid["open"] < valid["low"]) | (valid["open"] > valid["high"])
        | (valid["close"] < valid["low"]) | (valid["close"] > valid["high"])
    )
    if bad_mask.any():
        bad_dates = valid.loc[bad_mask, "trade_date"].tolist()
        rep.add("ohlc", Severity.ERROR, f"{asset_code} OHLC 域错误 {len(bad_dates)} 行: {bad_dates[:5]}")
        out = out.drop(valid.loc[bad_mask].index)

    # 3) 超阈收益且非触板日（停牌行 log_return 为 NULL 自然跳过）
    valid = out[(out["suspended"] == 0) & out["log_return"].notna()]
    ret_bad = valid[
        (valid["log_return"].abs() > RETURN_ERROR_ABS) & (valid["limit_hit"].isna())
    ]
    if len(ret_bad):
        detail = [
            f"{r.trade_date} r={r.log_return:+.4f}" for r in ret_bad.head(5).itertuples()
        ]
        rep.add(
            "log_return", Severity.ERROR,
            f"{asset_code} |log_return|>{RETURN_ERROR_ABS:.0%} 且非触板 {len(ret_bad)} 行: {detail}",
        )
        out = out.drop(ret_bad.index)

    return rep, out.sort_values("trade_date").reset_index(drop=True)


def check_calendar(
    df: pd.DataFrame, calendar: list[date], asset_code: str, list_date: date | None
) -> QualityReport:
    """日级检查：交易日历对照（停牌已由适配层生成占位行，此处兜底报告残余缺口）。"""
    rep = QualityReport()
    if df.empty or not calendar:
        return rep
    have = set(df["trade_date"])
    first, last = df["trade_date"].iloc[0], df["trade_date"].iloc[-1]
    start_from = max(first, list_date) if list_date else first
    missing = [
        d for d in calendar
        if start_from <= d <= last and d not in have
    ]
    if missing:
        rep.add("calendar", Severity.WARN, f"{asset_code} 日历缺口 {len(missing)} 天: {missing[:5]}")

    susp = df[df["suspended"] == 1]
    if len(susp):
        days = susp["trade_date"].tolist()
        rep.add("suspended", Severity.WARN, f"{asset_code} 停牌占位 {len(days)} 行: {days[:5]}")
    return rep
