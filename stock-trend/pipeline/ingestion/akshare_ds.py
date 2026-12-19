"""akshare 适配器（主源）：ak.stock_zh_a_hist（个股，前复权）+ ak.index_zh_a_hist（HS300）。

职责（方案 5.3）：
- 中文列名映射与单位换算（成交量"手"→"股"）
- 指数退避重试（2s/8s/30s）+ 调用间隔限频（东财有 IP 级限流，实测需 3s+ 间隔）
- 涨跌停/一字板标注（limit_hit，按板块与日期的涨跌停幅度 + 容差 0.15pp）
- 停牌占位行生成（对照交易日历，价格为 NULL、suspended=1、不删行——方案 5.2）
- log_return 基于 close 计算（跨停牌日使用前一有效收盘价）
"""

import logging
import time
from datetime import date

import numpy as np
import pandas as pd

from .assets import Asset, limit_pct
from .base import DataSource, DataSourceError, QUOTE_COLUMNS

logger = logging.getLogger(__name__)

# 涨停判定容差：涨跌幅 ≥ 涨停线 − 0.15 个百分点即视为触板
# （主板 10% 板上常见 10.01~10.05% 的四舍五入，容差吸收之）
LIMIT_TOLERANCE_PCT = 0.15


class AkshareDataSource(DataSource):
    name = "akshare"

    def __init__(
        self,
        retries: int = 3,
        backoff_seconds: tuple = (2, 8, 30),
        sleep_between_calls: float = 3.0,
        calendar_cache: list[date] | None = None,
    ):
        self._retries = retries
        self._backoff = backoff_seconds
        self._sleep_between = sleep_between_calls
        self._calendar_cache = calendar_cache

    # ---- 对外接口 ----

    def fetch_quotes(self, asset: Asset, start: date, end: date) -> pd.DataFrame:
        raw = self._fetch_with_retry(asset, start, end)
        time.sleep(self._sleep_between)  # 限频
        if raw is None or raw.empty:
            logger.info("%s %s~%s 无数据", asset.asset_code, start, end)
            return pd.DataFrame(columns=QUOTE_COLUMNS)
        df = self._normalize(raw, asset)
        df = self._annotate(df, asset, start, end)
        return df

    def fetch_trade_calendar(self, start: date, end: date) -> list[date]:
        if self._calendar_cache is not None:
            return [d for d in self._calendar_cache if start <= d <= end]
        cal = self._fetch_calendar_with_retry()
        self._calendar_cache = cal
        return [d for d in cal if start <= d <= end]

    # ---- 原始拉取 ----

    def _fetch_raw(self, asset: Asset, start: date, end: date) -> pd.DataFrame:
        import akshare as ak

        if asset.is_index:
            return ak.index_zh_a_hist(
                symbol="000300", period="daily",
                start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"),
            )
        return ak.stock_zh_a_hist(
            symbol=asset.asset_code, period="daily", adjust="qfq",
            start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"),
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
                    "akshare 拉取 %s %s~%s 失败(第%d次): %s，%ss 后重试",
                    asset.asset_code, start, end, attempt + 1, exc, wait,
                )
                time.sleep(wait)
        raise DataSourceError(
            f"akshare 拉取 {asset.asset_code} {start}~{end} 重试耗尽: {last_exc}"
        ) from last_exc

    def _fetch_calendar_with_retry(self) -> list[date]:
        import akshare as ak

        last_exc: Exception | None = None
        for attempt in range(self._retries):
            try:
                cal = ak.tool_trade_date_hist_sina()
                return [d if isinstance(d, date) else d.date()
                        for d in pd.to_datetime(cal["trade_date"]).dt.date]
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                wait = self._backoff[min(attempt, len(self._backoff) - 1)]
                logger.warning("交易日历拉取失败(第%d次): %s，%ss 后重试", attempt + 1, exc, wait)
                time.sleep(wait)
        raise DataSourceError(f"交易日历拉取重试耗尽: {last_exc}") from last_exc

    # ---- 归一化与标注 ----

    @staticmethod
    def _normalize(df: pd.DataFrame, asset: Asset) -> pd.DataFrame:
        """中文列名映射 + 数值清洗 + 单位换算。"""
        col_map = {
            "日期": "trade_date", "开盘": "open", "收盘": "close", "最高": "high",
            "最低": "low", "成交量": "volume", "涨跌幅": "pct_chg",
        }
        missing = [c for c in col_map if c not in df.columns]
        if missing:
            raise DataSourceError(
                f"{asset.asset_code} 返回列异常: 缺 {missing}（实际 {list(df.columns)}）"
            )
        out = df.rename(columns=col_map)[list(col_map.values())].copy()
        out["trade_date"] = pd.to_datetime(out["trade_date"]).dt.date
        for c in ("open", "high", "low", "close", "pct_chg"):
            out[c] = pd.to_numeric(out[c], errors="coerce")
        out["volume"] = (pd.to_numeric(out["volume"], errors="coerce").fillna(0) * 100).astype("int64")
        out = out.drop_duplicates(subset="trade_date").sort_values("trade_date").reset_index(drop=True)
        return out

    def _annotate(
        self, df: pd.DataFrame, asset: Asset, start: date, end: date
    ) -> pd.DataFrame:
        """涨跌停/一字板标注 + 停牌占位行 + log_return。"""
        # 统一保证 suspended 列存在（无停牌占位时由源数据缺省 0）
        if "suspended" not in df.columns:
            df = df.copy()
            df["suspended"] = 0

        # 1) 停牌占位行：交易日历上存在但源无数据的日子（上市后、end 前的缺口）
        cal = self.fetch_trade_calendar(start, end)
        first = df["trade_date"].iloc[0]
        list_from = asset.list_date or first
        have = set(df["trade_date"])
        gaps = [
            d for d in cal
            if d not in have and d >= max(first, list_from) and d < df["trade_date"].iloc[-1]
        ]
        if gaps:
            placeholder = pd.DataFrame({"trade_date": gaps})
            for c in ("open", "high", "low", "close", "volume", "pct_chg", "log_return"):
                placeholder[c] = None
            placeholder["limit_hit"] = None
            placeholder["suspended"] = 1
            df = pd.concat([df, placeholder], ignore_index=True)
        df = df.sort_values("trade_date").reset_index(drop=True)

        # 2) 涨跌停标注
        df["limit_hit"] = df.apply(lambda r: self._limit_hit(r, asset), axis=1)
        df["suspended"] = df["suspended"].fillna(0).astype("int8")

        # 3) log_return：ln(close_t / 前一有效 close)（跨停牌日）
        close = df["close"].astype(float)
        prev = close.shift(1)
        # 停牌日 close 为 NULL：其 log_return 为 NULL；复牌日用前一有效收盘
        prev_valid = prev.copy()
        idx = df.index.tolist()
        last_valid = None
        valid_map = {}
        for i in idx:
            c = close.iloc[i]
            valid_map[i] = last_valid  # 该行的"前一有效收盘"
            if pd.notna(c):
                last_valid = c
        df["log_return"] = [
            float(np.log(c / v)) if pd.notna(c) and v is not None else None
            for c, v in zip(close, (valid_map[i] for i in idx))
        ]
        return df

    @staticmethod
    def _limit_hit(row: pd.Series, asset: Asset) -> str | None:
        if asset.is_index or row.get("suspended") == 1:
            return None
        pct = row.get("pct_chg")
        if pct is None or pd.isna(pct):
            return None
        lp = limit_pct(asset, row["trade_date"])
        if lp is None:
            return None
        lim_pct = lp * 100
        o, h, l, c = row.get("open"), row.get("high"), row.get("low"), row.get("close")
        one_word = (
            pd.notna(o) and pd.notna(h) and pd.notna(l) and pd.notna(c)
            and round(float(o), 4) == round(float(h), 4)
            == round(float(l), 4) == round(float(c), 4)
        )
        if pct >= lim_pct - LIMIT_TOLERANCE_PCT:
            return "ONE_WORD_UP" if one_word else "LIMIT_UP"
        if pct <= -lim_pct + LIMIT_TOLERANCE_PCT:
            return "ONE_WORD_DOWN" if one_word else "LIMIT_DOWN"
        return None
