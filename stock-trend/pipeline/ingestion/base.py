"""DataSource 抽象接口（开发方案 5.3：适配层封装，接口变动只改适配层）。

与 cny-yield 不同：数据对象是"每资产一条日频 OHLCV 序列"，故以 DataFrame
（标准化列 schema）为传输载体，而非曲线数据点。

标准化列 schema（QuoteFrame）：
    trade_date  date        交易日
    open/high/low/close     float，前复权价（指数为原始点位）
    volume      int         成交量（股；akshare 返回"手"由适配层换算）
    pct_chg     float       涨跌幅（%）
    log_return  float       日对数收益（由适配层基于 close 计算，停牌日 NULL）
    limit_hit   str|None    LIMIT_UP/LIMIT_DOWN/ONE_WORD_UP/ONE_WORD_DOWN，指数恒 None
    suspended   int         1=停牌（价格为 NULL 的占位行）
"""

import logging
from abc import ABC, abstractmethod
from datetime import date

import pandas as pd

logger = logging.getLogger(__name__)

QUOTE_COLUMNS = [
    "trade_date", "open", "high", "low", "close", "volume",
    "pct_chg", "log_return", "limit_hit", "suspended",
]


class DataSourceError(RuntimeError):
    """数据源访问失败（重试耗尽后抛出，上层决定跳过该资产）。"""


class DataSource(ABC):
    """数据源适配器抽象。实现方负责：中文列名映射、单位换算、重试与限频、
    涨跌停/停牌标注、log_return 计算。"""

    name: str = "abstract"

    @abstractmethod
    def fetch_quotes(self, asset_code: str, start: date, end: date) -> pd.DataFrame:
        """拉取 [start, end] 闭区间某资产全部日频行情（标准化 schema）；失败抛 DataSourceError。"""

    @abstractmethod
    def fetch_trade_calendar(self, start: date, end: date) -> list[date]:
        """拉取交易日历（质量校验的日级对照基准）。"""
