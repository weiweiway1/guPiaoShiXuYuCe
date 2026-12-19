"""一次性运维：给已上线（ACTIVE）模型补样本外指标，前端"历史表现"卡展示用。

来源优先级：window_compare.json（2022-07 起半年滚动）> experiment_record 最新一条的
overall（2015-2025 walk-forward）。已有 accuracy 的行不动。
用法（宿主机，仓库根目录）：
    MYSQL_PORT=3307 python3 -m pipeline.experiments.patch_registry_metrics
"""
import json
from pathlib import Path

import pymysql

from .. import config

conn = pymysql.connect(host=config.MYSQL_HOST, port=config.MYSQL_PORT, user=config.MYSQL_USER,
                       password=config.MYSQL_PASSWORD, db=config.MYSQL_DB)
cmp_rows = []
p = Path(config.ARTIFACT_DIR) / "experiments" / "window" / "window_compare.json"
if p.exists():
    cmp_rows = json.loads(p.read_text(encoding="utf-8"))


def recent(arch: str, h: int):
    for r in cmp_rows:
        if r["h"] == h and r["window"] == "full":
            return r["accuracy"], r["macro_f1"], "2022-07 起半年滚动样本外"
    return None


with conn.cursor(pymysql.cursors.DictCursor) as cur:
    cur.execute("SELECT model_id, metrics_summary, status FROM model_registry WHERE status = 'ACTIVE'")
    for row in cur.fetchall():
        m = json.loads(row["metrics_summary"]) if row["metrics_summary"] else {}
        if m.get("accuracy") is not None:
            print("skip(已有)", row["model_id"])
            continue
        mid = row["model_id"]
        arch, h = mid.split("_h")[0], int(mid.split("_h")[1].split("_")[0])
        got = recent(arch, h) if arch == "lstm" else None
        if got:
            acc, f1, period = got
        else:
            cur.execute("SELECT metrics_json FROM experiment_record WHERE model_id = %s ORDER BY exp_id DESC LIMIT 1", (mid,))
            rec = cur.fetchone()
            if not rec:
                print("skip(无记录)", mid)
                continue
            o = json.loads(rec["metrics_json"])["overall"]
            acc, f1, period = o["accuracy"], o["macro_f1"], "2015-2025 walk-forward 样本外"
        m.update({"accuracy": acc, "macro_f1": f1, "eval_period": period})
        cur.execute("UPDATE model_registry SET metrics_summary = %s WHERE model_id = %s",
                    (json.dumps(m, ensure_ascii=False), mid))
        print("updated", mid, f"acc={acc} f1={f1} ({period})")
conn.commit()
conn.close()
