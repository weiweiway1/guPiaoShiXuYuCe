"""存储层（方案 5.3 双写）：MySQL index_daily 批量 upsert + Parquet 快照。

- log_return 落库后按 asset_code 全序列重算（跨批次边界一致，幂等）；
  ingestion 批次内计算的 log_return 仅供点级校验参考
- data_version 每次回补/更新任务 +1，行级标记数据快照版本；
  变动级校验只扫本次 data_version 的新行（复核豁免持久化）
- Parquet 快照：long 格式（asset_code × trade_date 全表），训练侧只读快照
"""

import logging
from datetime import date
from pathlib import Path

import pandas as pd

from . import config
from .db import get_conn

logger = logging.getLogger(__name__)


class Storage:
    _UPSERT_SQL = """
        INSERT INTO index_daily
            (asset_code, trade_date, open, high, low, close, volume,
             pct_chg, log_return, limit_hit, suspended, data_version)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) AS new
        ON DUPLICATE KEY UPDATE
            open = new.open, high = new.high, low = new.low, close = new.close,
            volume = new.volume, pct_chg = new.pct_chg, log_return = new.log_return,
            limit_hit = new.limit_hit, suspended = new.suspended,
            data_version = new.data_version
    """

    # ---- 版本与游标 ----

    def next_data_version(self) -> int:
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT COALESCE(MAX(data_version), 0) FROM index_daily")
            (v,) = cur.fetchone()
            return int(v) + 1

    def max_trade_date(self, asset_code: str) -> date | None:
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT MAX(trade_date) FROM index_daily WHERE asset_code = %s AND suspended = 0",
                (asset_code,),
            )
            (d,) = cur.fetchone()
            return d

    def count_rows(self, asset_code: str | None = None) -> int:
        sql = "SELECT COUNT(*) FROM index_daily"
        params: tuple = ()
        if asset_code:
            sql += " WHERE asset_code = %s"
            params = (asset_code,)
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            (n,) = cur.fetchone()
            return int(n)

    # ---- 行情写入 ----

    def upsert_quotes(self, df: pd.DataFrame, asset_code: str, data_version: int) -> int:
        """批量 upsert 某资产标准化行情（含停牌占位行）。落库即 commit（硬规约十二-1）。"""
        if df is None or df.empty:
            return 0

        def _v(x):
            """NaN/NaT -> None（pymysql 不接受 NaN）。"""
            return None if x is None or pd.isna(x) else x

        rows = [
            (
                asset_code, r.trade_date, _v(r.open), _v(r.high), _v(r.low), _v(r.close),
                int(r.volume) if r.volume is not None and not pd.isna(r.volume) else None,
                _v(r.pct_chg), _v(r.log_return), _v(r.limit_hit),
                int(r.suspended), data_version,
            )
            for r in df.itertuples()
        ]
        with get_conn() as conn, conn.cursor() as cur:
            cur.executemany(self._UPSERT_SQL, rows)
            conn.commit()
        return len(rows)

    def refresh_log_returns(self, asset_codes: list[str] | None = None) -> None:
        """按 asset_code 全序列重算 log_return（跨停牌日用前一有效收盘），幂等。"""
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE index_daily d
                JOIN (
                    SELECT asset_code, trade_date, close,
                           LAG(close) OVER (
                               PARTITION BY asset_code ORDER BY trade_date
                           ) AS prev_close
                    FROM index_daily
                ) t ON d.asset_code = t.asset_code AND d.trade_date = t.trade_date
                SET d.log_return = CASE
                    WHEN t.close IS NOT NULL AND t.prev_close IS NOT NULL AND t.prev_close > 0
                        THEN LN(t.close / t.prev_close)
                    ELSE NULL
                END
                """
            )
            conn.commit()

    # ---- 变动级校验支持 ----

    def delete_points(self, keys: list[tuple]) -> int:
        """删除指定行（变动级 ERROR 复核流程）。keys: [(asset_code, trade_date)]"""
        if not keys:
            return 0
        with get_conn() as conn, conn.cursor() as cur:
            cur.executemany(
                "DELETE FROM index_daily WHERE asset_code=%s AND trade_date=%s",
                keys,
            )
            conn.commit()
            return cur.rowcount if cur.rowcount > 0 else len(keys)

    def outlier_return_rows(
        self, min_abs: float, data_version: int | None = None
    ) -> list[dict]:
        """库内 |log_return| ≥ min_abs 且非触板的行（变动级校验数据源）。

        data_version 不为 None 时只查本次任务新入库的行——人工复核豁免的
        历史极端行情（真实涨跌停/复牌跳空）不因例行更新被反复删除。
        """
        sql = """
            SELECT asset_code, trade_date, log_return FROM index_daily
            WHERE log_return IS NOT NULL AND ABS(log_return) >= %s
              AND limit_hit IS NULL
        """
        params: list = [min_abs]
        if data_version is not None:
            sql += " AND data_version = %s"
            params.append(data_version)
        sql += " ORDER BY asset_code, trade_date"
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            return [
                {"asset_code": a, "trade_date": d, "log_return": float(v)}
                for a, d, v in cur.fetchall()
            ]

    def outlier_new_rows(
        self, pre_max_dates: dict, min_abs: float
    ) -> list[dict]:
        """变动级校验（方案 5.2）：只扫各资产**新增日期**的行。

        pre_max_dates: {asset_code: 回补前该资产已有最大有效交易日（或 None）}
        只查 trade_date > pre_max 的行——人工复核豁免过的历史行（真实极端
        行情）永不重扫，复核豁免持久保留（钱荒事故教训：禁止全表扫描反复删
        已复核数据）。
        """
        out: list[dict] = []
        with get_conn() as conn, conn.cursor() as cur:
            for code, pre_max in pre_max_dates.items():
                if pre_max is None:
                    cur.execute(
                        """
                        SELECT asset_code, trade_date, log_return FROM index_daily
                        WHERE asset_code = %s AND log_return IS NOT NULL
                          AND ABS(log_return) >= %s AND limit_hit IS NULL
                        ORDER BY trade_date
                        """,
                        (code, min_abs),
                    )
                else:
                    cur.execute(
                        """
                        SELECT asset_code, trade_date, log_return FROM index_daily
                        WHERE asset_code = %s AND trade_date > %s
                          AND log_return IS NOT NULL
                          AND ABS(log_return) >= %s AND limit_hit IS NULL
                        ORDER BY trade_date
                        """,
                        (code, pre_max, min_abs),
                    )
                out.extend(
                    {"asset_code": a, "trade_date": d, "log_return": float(v)}
                    for a, d, v in cur.fetchall()
                )
        return out

    # ---- Parquet 快照 ----

    def write_parquet(self) -> int:
        """全表 long 格式写 Parquet（训练快照：33 资产全历史）。"""
        with get_conn() as conn:
            df = pd.read_sql(
                """
                SELECT asset_code, trade_date, open, high, low, close, volume,
                       pct_chg, log_return, limit_hit, suspended, data_version
                FROM index_daily
                ORDER BY asset_code, trade_date
                """,
                conn,
            )
        if df.empty:
            logger.warning("index_daily 无数据，跳过 Parquet 快照")
            return 0
        path = Path(config.PARQUET_DIR)
        path.mkdir(parents=True, exist_ok=True)
        out = path / "quotes.parquet"
        df.to_parquet(out, index=False)
        logger.info("Parquet 快照 %s <- %d 行（%d 资产）", out, len(df), df["asset_code"].nunique())
        return len(df)
