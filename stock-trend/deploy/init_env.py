"""Create private Compose settings for a new local development database."""
import os
import secrets
from pathlib import Path

path = Path(__file__).with_name(".env")
if path.exists():
    raise SystemExit("已存在 .env，保留原设置。")

with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
    for name in ("MYSQL_ROOT_PASSWORD", "MYSQL_PASSWORD", "JWT_SECRET"):
        f.write(f"{name}={secrets.token_hex(32)}\n")
print("本机配置已生成。")
