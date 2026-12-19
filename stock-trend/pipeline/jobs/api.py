"""pipeline 任务管理端点（方案八：app-server / 调度器调用）。

- POST /jobs/update          增量更新链（工作日 17:00 调度）：
    回补(校验+落库+快照) → 趋势分析重算
    → 模型重载 → 切换缓存版本
- POST /jobs/backfill        手动全量回补（方案 5.3）
- GET  /jobs/status/{id}     任务状态查询
- GET  /jobs                 任务列表
- GET  /healthz
"""

import logging
from datetime import date
from typing import Optional

import requests
from fastapi import BackgroundTasks, FastAPI
from pydantic import BaseModel

from .. import config, db
from ..analysis import run_analysis
from ..backfill import run_backfill

logger = logging.getLogger("pipeline.jobs")

app = FastAPI(title="stock-trend pipeline jobs", version="0.1.0")


def _daily_update_chain() -> None:
    """每日更新链（方案八）。单点失败不扩散。"""
    summary = run_backfill(trigger_by="api:/jobs/update")
    if summary.get("status") not in ("SUCCESS", "PARTIAL"):
        logger.error("回补失败，跳过后续链路: %s", summary.get("error"))
        return
    try:
        ana = run_analysis(trigger_by="api:/jobs/update")
        logger.info("趋势分析表重算: %s", ana)
    except Exception as exc:  # noqa: BLE001
        logger.error("趋势分析表重算失败: %s", exc)
    try:
        response = requests.post("http://model-service:8000/internal/reload?wait=true", timeout=180)
        response.raise_for_status()
        logger.info("已完成模型重载")
    except requests.RequestException:
        # 输入数据已更新，仍需淘汰旧行情的预测。
        logger.exception("模型重载失败，继续清理行情缓存")
    try:
        import redis

        with redis.Redis(host=config.REDIS_HOST, port=config.REDIS_PORT,
                         socket_connect_timeout=2, socket_timeout=3) as cache:
            epoch = cache.incr("pred:stocktrend:v2:epoch")
            logger.info("预测缓存版本已切换至 %s", epoch)
    except Exception:
        logger.exception("预测缓存版本切换失败")


class UpdateRequest(BaseModel):
    pass  # 增量更新无参数：各资产从库内最后有效交易日续拉


class BackfillRequest(BaseModel):
    start: date = date(2010, 1, 1)
    end: Optional[date] = None
    force_full: bool = False
    allow_extreme: bool = False
    assets: Optional[str] = None


@app.post("/jobs/update")
def trigger_update(req: UpdateRequest, background: BackgroundTasks):
    background.add_task(_daily_update_chain)
    return {"code": 0, "message": "增量更新链已提交后台执行（回补→分析→重载→切换缓存版本）", "data": None}


@app.post("/jobs/backfill")
def trigger_backfill(req: BackfillRequest, background: BackgroundTasks):
    background.add_task(
        run_backfill,
        start=req.start,
        end=req.end,
        force_full=req.force_full,
        allow_extreme=req.allow_extreme,
        assets_filter=req.assets.split(",") if req.assets else None,
        trigger_by="api:/jobs/backfill",
    )
    return {"code": 0, "message": "全量回补已提交后台执行", "data": None}


@app.get("/jobs/status/{task_id}")
def job_status(task_id: int):
    with db.get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, task_type, status, started_at, finished_at, error_msg, trigger_by "
            "FROM task_log WHERE id = %s",
            (task_id,),
        )
        row = cur.fetchone()
    if row is None:
        return {"code": 404, "message": "任务不存在", "data": None}
    keys = ("id", "task_type", "status", "started_at", "finished_at", "error_msg", "trigger_by")
    return {"code": 0, "message": "ok", "data": dict(zip(keys, row))}


@app.get("/jobs")
def job_list(limit: int = 20):
    with db.get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, task_type, status, started_at, finished_at, error_msg, trigger_by "
            "FROM task_log ORDER BY id DESC LIMIT %s",
            (limit,),
        )
        rows = cur.fetchall()
    keys = ("id", "task_type", "status", "started_at", "finished_at", "error_msg", "trigger_by")
    return {
        "code": 0,
        "message": "ok",
        "data": [dict(zip(keys, r)) for r in rows],
    }


@app.get("/healthz")
def healthz():
    try:
        with db.get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
        return {"status": "ok", "mysql": "up"}
    except Exception as exc:  # noqa: BLE001
        return {"status": "degraded", "mysql": str(exc)}


if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    uvicorn.run(app, host="0.0.0.0", port=8000)
