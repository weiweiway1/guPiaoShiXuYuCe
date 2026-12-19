"""终模型训练与注册（M4 收尾）：全历史训练 h=5 主任务终模型，工件入库 ACTIVE。

独立于评估脚本（评估已完成，不重跑折循环）：
    python -m pipeline.experiments.run_final --arch lstm,cnn_lstm,lstm_attn,transformer

工件规范（方案 6.2）：{model.pt + config.json + scaler_stats.npz(含 seq 统计) +
metrics_summary.json}，注册 model_registry status=ACTIVE → model-service reload 后可推理。
"""

import argparse
import json
import logging
import sys

import numpy as np

from ..experiments.run_dl import _load_all, _train_final, ARCH_TYPES
from ..db import get_conn

logger = logging.getLogger("pipeline.run_final")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="终模型训练与注册（h=5 主任务）")
    parser.add_argument("--arch", default="lstm,cnn_lstm,lstm_attn,transformer")
    parser.add_argument("--horizon", type=int, default=5)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    archs = [a.strip() for a in args.arch.split(",")]
    ds, quotes, X_seq, X_sca, s_idx, scalar_cols = _load_all()
    ds["_d"] = __import__("pandas").to_datetime(ds["trade_date"])   # _train_final 依赖
    ok_seq = ~np.isnan(X_seq[:, -1, 0])

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT COALESCE(MAX(data_version), 0) FROM index_daily")
        (data_version,) = cur.fetchone()

    results = {}
    try:
        import torch
        device = "cuda" if torch.cuda.is_available() else "cpu"
    except ImportError:
        device = "cpu"
    logger.info("终模型训练 device=%s", device)
    for arch in archs:
        try:
            path = _train_final(arch, ARCH_TYPES[arch], args.horizon, ds, X_seq, X_sca,
                                s_idx, ok_seq, scalar_cols, int(data_version), None,
                                device=device, quotes=quotes)
            results[arch] = path
        except Exception as exc:  # noqa: BLE001
            logger.exception("终模型 %s 训练失败: %s", arch, exc)
            results[arch] = f"FAILED: {exc}"
    print(json.dumps(results, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
