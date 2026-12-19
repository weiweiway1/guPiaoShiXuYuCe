"""ingestion 包导出。"""

from .akshare_ds import AkshareDataSource
from .sina_ds import SinaDataSource
from .assets import Asset, load_assets, limit_pct
from .base import DataSource, DataSourceError, QUOTE_COLUMNS
from .quality import (
    RETURN_ERROR_ABS,
    QualityReport,
    check_calendar,
    check_quotes,
)

__all__ = [
    "AkshareDataSource", "SinaDataSource", "DataSource", "DataSourceError", "QUOTE_COLUMNS",
    "Asset", "load_assets", "limit_pct",
    "RETURN_ERROR_ABS", "QualityReport", "check_calendar", "check_quotes",
]


def make_source(name: str = "akshare", **kwargs) -> DataSource:
    if name == "akshare":
        return AkshareDataSource(**kwargs)
    if name == "sina":
        return SinaDataSource(**kwargs)
    raise ValueError(f"未知数据源: {name}")
