"""stock-trend model-service：FastAPI + PyTorch 推理微服务（方案八）。

端点（内部服务，仅容器网络可达）：
- GET  /healthz
- POST /internal/predict        {stock_code, model_id, horizon} → 趋势三分类 + 收益区间
- POST /internal/predict/batch  [{...}, ...] → 列表
- POST /internal/reload         异步语义：即时返回 accepted，注册中心状态为准，
                                后台线程重载。内部更新任务可通过 wait=true 等待模型切换。

推理链路：registry(ACTIVE) → load_artifact（与训练共用 build_model/load）→
features.infer.infer_sample（与训练共用特征路径）→ 标准化 → predict。
"""

import logging
import threading

import numpy as np
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from pipeline.features.infer import infer_sample
from pipeline.models.common import load_artifact, predict

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("model-service")

app = FastAPI(title="stock-trend model-service", version="0.1.0")

_LOCK = threading.RLock()
_RELOAD_LOCK = threading.Lock()
_MODELS: dict[str, dict] = {}   # model_id -> {model, cfg, mean, std, seq_mean, seq_std, horizon}
_RELOADING = {"state": "idle"}


def _active_registry() -> list[dict]:
    from pipeline.db import get_conn

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT model_id, artifact_path, horizons FROM model_registry "
            "WHERE status = 'ACTIVE' AND artifact_path IS NOT NULL"
        )
        rows = cur.fetchall()
    return [{"model_id": m, "artifact_path": p, "horizons": h} for m, p, h in rows]


def _load_all() -> None:
    loaded: dict[str, dict] = {}
    for row in _active_registry():
        try:
            model, cfg, mean, std, seq_mean, seq_std = load_artifact(row["artifact_path"])
            loaded[row["model_id"]] = {
                "model": model, "cfg": cfg, "mean": mean, "std": std,
                "seq_mean": seq_mean, "seq_std": seq_std,
                "horizon": cfg.horizon,
            }
            logger.info("已加载 %s（h=%d, %s）", row["model_id"], cfg.horizon, row["artifact_path"])
        except Exception as exc:  # noqa: BLE001
            logger.error("加载 %s 失败: %s", row["model_id"], exc)
    with _LOCK:
        _MODELS.clear()
        _MODELS.update(loaded)


def _reload_background() -> bool:
    # 只有重载互斥。读取工件期间，推理仍可使用上一版模型。
    with _RELOAD_LOCK:
        _RELOADING["state"] = "running"
        try:
            _load_all()
            _RELOADING["state"] = "ok"
            logger.info("reload 完成：ACTIVE 模型 %d 个", len(_MODELS))
            return True
        except Exception as exc:
            _RELOADING["state"] = f"failed: {exc}"
            logger.exception("reload 失败")
            return False


@app.on_event("startup")
def startup() -> None:
    _reload_background()


class PredictRequest(BaseModel):
    stock_code: str
    model_id: str
    horizon: int = 5
    as_of: str | None = None   # 历史回放基准日（YYYY-MM-DD；None=最新交易日）


def _predict_one(req: PredictRequest) -> dict:
    with _LOCK:
        entry = _MODELS.get(req.model_id)
    if entry is None:
        raise HTTPException(404, f"模型 {req.model_id} 不存在或未 ACTIVE（先 /internal/reload）")
    if req.horizon != entry["horizon"]:
        raise HTTPException(400, f"模型 {req.model_id} 训练 horizon={entry['horizon']}，请求 h={req.horizon}")

    cfg = entry["cfg"]
    sample = infer_sample(req.stock_code, as_of=req.as_of,
                          stock_codes=cfg.stock_codes, num_stocks=cfg.num_stocks)
    X_seq = sample["X_seq"].astype(np.float32)
    X_sca = sample["X_scalar"].astype(np.float32)
    # 标准化（与训练一致的统计量）
    X_sca = np.nan_to_num((X_sca - entry["mean"]) / entry["std"], nan=0.0)
    if entry["seq_mean"] is not None:
        X_seq = np.nan_to_num((X_seq - entry["seq_mean"]) / entry["seq_std"], nan=0.0)

    labels, probs, quants = predict(entry["model"], X_seq, X_sca, sample["stock_idx"])
    # quants: (1, h, 3) 逐日累计收益分位 → 路径输出
    q = quants[0]  # (h, 3)
    path = [
        {
            "step": k + 1,
            "ret_pred": float(q[k, 1]),
            "interval_low": float(q[k, 0]),
            "interval_high": float(q[k, 2]),
        }
        for k in range(q.shape[0])
    ]
    return {
        "stock_code": req.stock_code,
        "model_id": req.model_id,
        "horizon": req.horizon,
        "trend_pred": str(labels[0]),
        "prob_up": float(probs[0, 0]),
        "prob_flat": float(probs[0, 1]),
        "prob_down": float(probs[0, 2]),
        "ret_pred": path[-1]["ret_pred"],          # h 日累计（路径末点）
        "interval_low": path[-1]["interval_low"],
        "interval_high": path[-1]["interval_high"],
        "path": path,                              # 未来 1..h 逐日累计收益分位路径
        "as_of_date": sample["as_of_date"],
    }


@app.get("/healthz")
def healthz():
    return {"status": "ok", "active_models": len(_MODELS), "reload_state": _RELOADING["state"]}


@app.post("/internal/predict")
def predict_one(req: PredictRequest):
    return {"code": 0, "message": "ok", "data": _predict_one(req)}


@app.post("/internal/predict/batch")
def predict_batch(reqs: list[PredictRequest]):
    data = [_predict_one(r) for r in reqs]
    return {"code": 0, "message": "ok", "data": data}


@app.post("/internal/reload")
def reload_models(wait: bool = False):
    """默认立即响应。需要切换缓存版本的后台调用可等待本次重载。"""
    if wait:
        if not _reload_background():
            raise HTTPException(503, "模型重载失败")
        return {"code": 0, "message": "已完成模型重载", "data": {"state": "ok"}}
    if _RELOADING["state"] == "running":
        return {"code": 0, "message": "reload 进行中", "data": {"state": _RELOADING["state"]}}
    threading.Thread(target=_reload_background, daemon=True).start()
    return {"code": 0, "message": "reload 已提交后台执行，状态以注册中心为准", "data": None}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
