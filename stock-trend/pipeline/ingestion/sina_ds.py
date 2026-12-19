"""新浪备源（方案十四：适配层 + 备源 + Parquet 三重保险）。

- 个股：ak.stock_zh_a_daily（前复权，成交量单位=股，无 pct_chg 列——由复权
  close 序列计算）
- 指数：ak.stock_zh_index_daily（沪深300 = sh000300）
- 交易日历：与主源同一新浪接口（tool_trade_date_hist_sina）
- 标注（涨跌停/停牌/log_return）复用 AkshareDataSource._annotate

注意：新浪与东财的前复权基准不同，同资产跨源混用会在边界产生价格断点；
backfill 每资产单调用拉全历史，正常流程不会混源。
"""

import logging
import time
from datetime import date

import pandas as pd

from .akshare_ds import AkshareDataSource
from .assets import Asset
from .base import DataSource, DataSourceError, QUOTE_COLUMNS

logger = logging.getLogger(__name__)


def _sina_symbol(asset: Asset) -> str:
    if asset.is_index:
        return "sh000300"
    code = asset.asset_code
    return ("sh" if code.startswith("6") else "sz") + code


class SinaDataSource(DataSource):
    name = "sina"

    def __init__(
        self,
        retries: int = 3,
        backoff_seconds: tuple = (2, 8, 30),
        sleep_between_calls: float = 3.0,
    ):
        self._retries = retries
        self._backoff = backoff_seconds
        self._sleep_between = sleep_between_calls
        self._delegate = AkshareDataSource(retries=retries, backoff_seconds=backoff_seconds)

    def fetch_quotes(self, asset: Asset, start: date, end: date) -> pd.DataFrame:
        raw = self._fetch_with_retry(asset, start, end)
        time.sleep(self._sleep_between)  # 限频
        if raw is None or raw.empty:
            logger.info("[sina] %s %s~%s 无数据", asset.asset_code, start, end)
            return pd.DataFrame(columns=QUOTE_COLUMNS)
        df = self._normalize(raw, asset)
        df = self._delegate._annotate(df, asset, start, end)
        return df

    def fetch_trade_calendar(self, start: date, end: date) -> list[date]:
        return self._delegate.fetch_trade_calendar(start, end)

    # ---- 内部 ----

    def _fetch_raw(self, asset: Asset, start: date, end: date) -> pd.DataFrame:
        import akshare as ak

        if asset.is_index:
            df = ak.stock_zh_index_daily(symbol=_sina_symbol(asset))
            if df is None or df.empty:
                return df
            df = df.copy()
            df["date"] = pd.to_datetime(df["date"]).dt.date
            return df[(df["date"] >= start) & (df["date"] <= end)]
        return ak.stock_zh_a_daily(
            symbol=_sina_symbol(asset),
            start_date=start.strftime("%Y%m%d"),
            end_date=end.strftime("%Y%m%d"),
            adjust="qfq",
        )

    def _fetch_with_retry(self, asset: Asset, start: date, end: date) -> pd.DataFrame:
        last_exc: Exception | None = None
        for attempt in range(self._retries):
            try:
                return self._fetch_raw(asset, start, end)
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                wait = self._backoff[min(attempt, len(self._backoff) - 1)]
                logger.warning(
                    "[sina] 拉取 %s %s~%s 失败(第%d次): %s，%ss 后重试",
                    asset.asset_code, start, end, attempt + 1, exc, wait,
                )
                time.sleep(wait)
        raise DataSourceError(
            f"[sina] 拉取 {asset.asset_code} {start}~{end} 重试耗尽: {last_exc}"
        ) from last_exc

    @staticmethod
    def _normalize(df: pd.DataFrame, asset: Asset) -> pd.DataFrame:
        """英文列名映射 + pct_chg 计算（新浪无现成涨跌幅列）。"""
        col_map = {
            "date": "trade_date", "open": "open", "high": "high",
            "low": "low", "close": "close", "volume": "volume",
        }
        missing = [c for c in col_map if c not in df.columns]
        if missing:
            raise DataSourceError(
                f"[sina] {asset.asset_code} 返回列异常: 缺 {missing}（实际 {list(df.columns)}）"
            )
        out = df.rename(columns=col_map)[list(col_map.values())].copy()
        out["trade_date"] = pd.to_datetime(out["trade_date"]).dt.date
        for c in ("open", "high", "low", "close"):
            out[c] = pd.to_numeric(out[c], errors="coerce")
        out["volume"] = pd.to_numeric(out["volume"], errors="coerce").fillna(0).astype("int64")
        # pct_chg 基于复权 close 序列（比率不受复权缩放影响）
        out = out.sort_values("trade_date").reset_index(drop=True)
        ret = out["close"] / out["close"].shift(1) - 1
        out["pct_chg"] = (ret * 100).round(4)
        out = out.drop_duplicates(subset="trade_date").sort_values("trade_date").reset_index(drop=True)
        return out
