"""MySQL 连接与 task_log 任务日志（单点失败不扩散的落点）。

硬规约（方案十二-1）：pymysql 默认 autocommit=False，长任务必须
逐模型/逐批显式 commit，禁止依赖连接关闭时的隐式回滚。

容器外访问（开发期）：宿主端口映射 3307（与 cny-mysql 的 3306 错峰）。
"""

import logging
from contextlib import contextmanager
from datetime import datetime

import pymysql

from . import config

logger = logging.getLogger(__name__)


@contextmanager
def get_conn():
    conn = pymysql.connect(
        host=config.MYSQL_HOST,
        port=config.MYSQL_PORT,
        user=config.MYSQL_USER,
        password=config.MYSQL_PASSWORD,
        database=config.MYSQL_DB,
        charset="utf8mb4",
        autocommit=False,
    )
    try:
        yield conn
    finally:
        conn.close()


def start_task(task_type: str, trigger_by: str = "system") -> int:
    """任务开始：写 task_log 并返回 id。"""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO task_log (task_type, status, trigger_by) VALUES (%s, 'RUNNING', %s)",
            (task_type, trigger_by),
        )
        conn.commit()
        return cur.lastrowid


def finish_task(task_id: int, status: str, error_msg: str | None = None) -> None:
    """任务结束：RUNNING -> SUCCESS / PARTIAL / FAILED。"""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE task_log SET status=%s, finished_at=%s, error_msg=%s WHERE id=%s",
            (status, datetime.now(), (error_msg or "")[:60000] or None, task_id),
        )
        conn.commit()
