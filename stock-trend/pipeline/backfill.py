"""全量回补 / 增量更新（方案 5.3 / 11 W2-3，个股行情版）。

用法（容器内或宿主机直连 3307）：
    python -m pipeline.backfill                                  # 全量回补（默认，前复权基准刷新）
    python -m pipeline.backfill --assets 600519,HS300            # 只跑指定资产
    python -m pipeline.backfill --incremental                    # 断点续传（调试用）
    python -m pipeline.backfill --source sina                    # 直接指定备源

特性：
- **默认全量重拉**：前复权数据在除权日后全序列基准变化，全量重拉 + upsert 幂等
  保证库内价格始终为最新复权基准；每日更新链同样走全量（33 资产 ≈ 2 分钟）
- 主备源自动切换：主源(东财)单资产重试耗尽 → 新浪备源重试一次（方案十四三重保险）
- 单资产失败不扩散：该资产记 FAILED 列表，任务继续，整体 PARTIAL
- 质量校验：点级（OHLC 域/超阈收益/重复）→ 落库 → log_return 重算 →
  变动级（|log_return|≥11% 且非触板：ERROR 删除待复核，--allow-extreme 豁免）→
  Parquet 快照
- 变动级只扫**新增日期**的行（各资产回补前已有 max_trade_date 之后的日期）：
  人工复核豁免的历史行（真实极端行情）永不重扫——豁免持久保留（方案 5.2）
- task_log 记录任务状态（RUNNING -> SUCCESS / PARTIAL / FAILED）
"""

import argparse
import json
import logging
import sys
from datetime import date, timedelta

from . import config, db
from .ingestion import make_source, load_assets, check_calendar, check_quotes, RETURN_ERROR_ABS
from .storage import Storage

logger = logging.getLogger("pipeline.backfill")

DEFAULT_START = date(2010, 1, 1)
DEFAULT_SOURCE = "akshare"    # 主源（东财）；失败自动切 sina 备源
BACKUP_SOURCE = "sina"


def _fetch_asset(sources: dict, asset, start: date, end: date):
    """主源重试耗尽后自动切备源；返回 (DataFrame, 使用的源名)。"""
    order = [DEFAULT_SOURCE, BACKUP_SOURCE] if sources.get(DEFAULT_SOURCE) else [BACKUP_SOURCE]
    last_exc: Exception | None = None
    for name in order:
        if sources.get(name) is None:
            continue
        try:
            return sources[name].fetch_quotes(asset, start, end), name
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            logger.warning("资产 %s 源 %s 失败，切换下一源: %s", asset.asset_code, name, exc)
    raise last_exc or RuntimeError("无可用数据源")


def run_backfill(
    start: date = DEFAULT_START,
    end: date | None = None,
    incremental: bool = False,
    source: str = DEFAULT_SOURCE,
    allow_extreme: bool = False,
    assets_filter: list[str] | None = None,
    trigger_by: str = "cli",
) -> dict:
    """执行回补/更新，返回摘要 dict。异常不上抛（记录 task_log），供 CLI 与 jobs 复用。

    allow_extreme=True 为人工复核豁免：变动级 ERROR 行视为真实极端行情照常入库
    （仍记 ERROR 日志供论文说明）。
    """
    end = end or date.today()
    main_ds = make_source(source)
    backup_ds = main_ds if source == BACKUP_SOURCE else make_source(BACKUP_SOURCE)
    sources = {source: main_ds}
    if source != BACKUP_SOURCE:
        sources[BACKUP_SOURCE] = backup_ds
    storage = Storage()

    task_id = db.start_task("BACKFILL", trigger_by)
    data_version = storage.next_data_version()
    logger.info("回补任务 #%s 开始：data_version=%d 区间 %s~%s", task_id, data_version, start, end)

    all_assets = load_assets()
    if assets_filter:
        all_assets = [a for a in all_assets if a.asset_code in set(assets_filter)]
        missing = set(assets_filter) - {a.asset_code for a in all_assets}
        if missing:
            logger.warning("过滤名单中不存在的资产: %s", sorted(missing))

    per_asset: dict[str, dict] = {}
    failed_assets: list[str] = []
    pre_max_dates: dict[str, date | None] = {}
    try:
        # 交易日历一次拉取，全程复用（日级对照基准）；备源共享缓存（同一新浪接口）
        calendar = main_ds.fetch_trade_calendar(start, end)
        if source != BACKUP_SOURCE:
            backup_ds._delegate._calendar_cache = calendar

        for i, asset in enumerate(all_assets, 1):
            code = asset.asset_code
            r: dict = {}
            pre_max_dates[code] = storage.max_trade_date(code)
            try:
                fetch_from = start
                if incremental and pre_max_dates[code]:
                    # 断点续传：最后有效交易日 − 7 天起续拉（覆盖停牌缺口）
                    fetch_from = max(start, pre_max_dates[code] - timedelta(days=7))
                if fetch_from > end:
                    r["status"] = "SKIP"
                    r["message"] = f"库内最新 {pre_max_dates[code]} 已覆盖终点 {end}"
                    per_asset[code] = r
                    continue

                logger.info("[%d/%d] %s 拉取 %s~%s", i, len(all_assets), code, fetch_from, end)
                df, used_source = _fetch_asset(sources, asset, fetch_from, end)
                r["source"] = used_source

                # 1) 点级校验（剔除 ERROR 行）
                rep, clean = check_quotes(df, code)
                # 2) 日级校验（缺口/停牌报告，不影响入库）
                cal_slice = [d for d in calendar if fetch_from <= d <= end]
                rep.issues.extend(check_calendar(clean, cal_slice, code, asset.list_date).issues)
                r["fetched"] = int(len(df))
                r["quality"] = rep.summary()
                r["issues"] = [x.to_dict() for x in rep.issues if x.severity.value != "INFO"]

                # 3) 落库（逐资产即时 commit）
                stored = storage.upsert_quotes(clean, code, data_version)
                r["upserted"] = stored
                r["rows_total"] = storage.count_rows(code)
                r["status"] = "OK"
            except Exception as exc:  # noqa: BLE001 —— 单资产失败不扩散
                r["status"] = "FAILED"
                r["error"] = str(exc)
                failed_assets.append(code)
                logger.error("资产 %s 处理失败: %s", code, exc)
            finally:
                per_asset[code] = r

        # 4) log_return 全序列重算（幂等，跨批次边界一致）
        storage.refresh_log_returns()

        # 5) 变动级校验：只扫各资产**新增日期**的行（豁免持久保留）
        outliers_err = storage.outlier_new_rows(pre_max_dates, RETURN_ERROR_ABS)
        removed = 0
        if outliers_err and not allow_extreme:
            keys = [(o["asset_code"], o["trade_date"]) for o in outliers_err]
            removed = storage.delete_points(keys)
            storage.refresh_log_returns()
            logger.error(
                "变动级 ERROR 行 %d 个已删除（待人工复核，--allow-extreme 豁免）: %s",
                removed,
                [(o["asset_code"], o["trade_date"].isoformat(), round(o["log_return"], 4))
                 for o in outliers_err[:10]],
            )
        elif outliers_err:
            logger.error(
                "变动级 ERROR 行 %d 个经人工复核豁免，照常入库: %s",
                len(outliers_err),
                [(o["asset_code"], o["trade_date"].isoformat(), round(o["log_return"], 4))
                 for o in outliers_err[:10]],
            )
        outliers_warn = []  # 触板日的极端收益已由 limit_hit 标注，不告警

        # 6) Parquet 快照
        parquet_rows = storage.write_parquet()

        status = "PARTIAL" if failed_assets else "SUCCESS"
        summary = {
            "task_id": task_id,
            "status": status,
            "data_version": data_version,
            "assets_total": len(all_assets),
            "assets_failed": failed_assets,
            "chg_error_removed": removed,
            "chg_error_count": len(outliers_err),
            "parquet_rows": parquet_rows,
            "rows_total": storage.count_rows(),
            "per_asset": per_asset,
        }
        msg_parts = []
        if failed_assets:
            msg_parts.append(f"失败资产: {failed_assets}")
        if outliers_err:
            verb = "豁免入库" if allow_extreme else "已删除待复核"
            msg_parts.append(f"变动级ERROR {len(outliers_err)} 行{verb}")
        db.finish_task(task_id, status, "; ".join(msg_parts)[:60000] or None)
        logger.info(
            "回补任务 #%s 结束：%s（%d 资产，库内共 %d 行，Parquet %d 行）",
            task_id, status, len(all_assets), summary["rows_total"], parquet_rows,
        )
        return summary

    except Exception as exc:  # noqa: BLE001 —— 整体失败（如日历拉取失败）
        db.finish_task(task_id, "FAILED", str(exc))
        logger.exception("回补任务整体失败: %s", exc)
        return {"task_id": task_id, "status": "FAILED", "error": str(exc)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="个股行情回补 / 更新")
    parser.add_argument("--start", default="2010-01-01", help="回补起点（默认 2010-01-01）")
    parser.add_argument("--end", default=None, help="回补终点（默认今天）")
    parser.add_argument(
        "--incremental", action="store_true",
        help="断点续传模式（调试用；默认全量重拉保证前复权基准最新）",
    )
    parser.add_argument("--source", default=DEFAULT_SOURCE, choices=["akshare", "sina"])
    parser.add_argument(
        "--allow-extreme", action="store_true",
        help="人工复核豁免：变动级 ERROR 行视为真实极端行情照常入库",
    )
    parser.add_argument("--assets", default=None, help="只跑指定资产（逗号分隔，如 600519,HS300）")
    parser.add_argument("--json", dest="json_out", action="store_true", help="输出 JSON 摘要")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    summary = run_backfill(
        start=date.fromisoformat(args.start),
        end=date.fromisoformat(args.end) if args.end else None,
        incremental=args.incremental,
        source=args.source,
        allow_extreme=args.allow_extreme,
        assets_filter=args.assets.split(",") if args.assets else None,
        trigger_by="cli",
    )
    if args.json_out:
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    else:
        print(
            f"任务 #{summary['task_id']} {summary['status']}"
            + (f"：{summary.get('error')}" if summary.get("error") else "")
        )
        print(
            f"  资产 {summary.get('assets_total', '?')} 个（失败 {len(summary.get('assets_failed', []))}），"
            f"库内共 {summary.get('rows_total', '?')} 行，Parquet {summary.get('parquet_rows', '?')} 行"
        )
    return 0 if summary["status"] in ("SUCCESS", "PARTIAL") else 1


if __name__ == "__main__":
    sys.exit(main())
