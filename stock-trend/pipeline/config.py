"""全局配置：容器内读环境变量；宿主机开发时自动加载 deploy/.env。"""

import os
from pathlib import Path


def _load_dotenv_if_present() -> None:
    """宿主机开发便利：读取 deploy/.env（不覆盖已存在的环境变量）。"""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    env_file = Path(__file__).resolve().parent.parent / "deploy" / ".env"
    if env_file.exists():
        load_dotenv(env_file, override=False)


_load_dotenv_if_present()

MYSQL_HOST = os.getenv("MYSQL_HOST", "127.0.0.1")
MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
MYSQL_DB = os.getenv("MYSQL_DB", "stock_trend")
MYSQL_USER = os.getenv("MYSQL_USER", "stock")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "stock_pass")

REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))

# 工件目录：容器内 /artifact；宿主机开发落到仓库内 artifact/
_DEFAULT_HOST_ARTIFACT = str(Path(__file__).resolve().parent.parent / "artifact")
ARTIFACT_DIR = os.getenv(
    "ARTIFACT_DIR", "/artifact" if Path("/artifact").is_dir() else _DEFAULT_HOST_ARTIFACT
)
PARQUET_DIR = os.path.join(ARTIFACT_DIR, "parquet")

# ---- 趋势任务口径（方案 D1/D2）----
HORIZONS = (1, 5, 10)
MAIN_HORIZON = 5                 # 主任务 h
SIGMA_WINDOW = 60                # 自适应阈值的 σ 窗口
THRESHOLD_MULT = 0.5             # θ = 0.5·σ·√h
INDEX_CODE = "HS300"             # 市场因子（沪深300）
