"""深度模型训练协议。

多任务头共享编码器：
    分类头：该 horizon 的 3 类趋势 softmax（主任务）
    分位回归头：{q05, q50, q95} 收益（辅助任务，90% 区间 + 点预测）
    损失 = 加权 CE（逆频率，FLAT 不平衡）+ 0.5 × pinball
    早停监控 val 同型损失（含类别加权，方案规约十二-6）

协议（方案 6.2 训练段）：
    Adam(1e-3) + 梯度裁剪 5.0 + batch 1024 + 早停 patience=6 + 上限 80 轮
    固定种子 42

工件规范（方案 6.2 工件段）：
    {model.pt + config.json + scaler_stats.npz + metrics_summary.json}，
    训练侧与推理侧共用 build_model（杜绝结构漂移，规约十二-8）。

模型统一接口（四结构见同目录）：
    forward(x_seq, x_scalar, stock_idx) -> (logits (B,3), quantiles (B,3))
"""

import copy
import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

logger = logging.getLogger(__pipeline_models := "pipeline.models")  # noqa: F841

QUANTILES = (0.05, 0.5, 0.95)
SEED = 42
LABELS = ("UP", "FLAT", "DOWN")


@dataclass
class DLConfig:
    """模型超参与结构参数（工件 config.json 内容）。"""

    model_id: str
    model_type: str                       # LSTM/CNN_LSTM/LSTM_ATTN/TRANSFORMER
    horizon: int = 5                      # 本模型的目标 horizon（与基线逐 h 协议对齐）
    window_l: int = 60
    input_dim: int = 8                    # 序列特征维（X_seq 末维）
    scalar_dim: int = 0                   # 标量特征维（编码器输出拼接）
    emb_dim: int = 8                      # 股票 embedding 维（方案 6.1-7）
    num_stocks: int = 32
    hidden: int = 64
    num_layers: int = 1
    d_model: int = 64                     # Transformer
    nhead: int = 4
    feature_version: str = "v1"
    train_window: str = ""
    as_of: str = ""
    stock_codes: list[str] = field(default_factory=list)


def build_model(cfg: DLConfig):
    """按类型构造模型（训练与推理共用，结构一致规约）。"""
    from .cnn_lstm import CNNLSTMModel
    from .lstm import LSTMModel
    from .lstm_attn import LSTMAttentionModel
    from .transformer import TransformerModel

    common = dict(
        input_dim=cfg.input_dim, scalar_dim=cfg.scalar_dim,
        emb_dim=cfg.emb_dim, num_stocks=cfg.num_stocks, horizon=cfg.horizon,
    )
    if cfg.model_type == "LSTM":
        return LSTMModel(hidden=cfg.hidden, num_layers=cfg.num_layers, **common)
    if cfg.model_type == "CNN_LSTM":
        return CNNLSTMModel(hidden=cfg.hidden, **common)
    if cfg.model_type == "LSTM_ATTN":
        return LSTMAttentionModel(hidden=cfg.hidden, **common)
    if cfg.model_type == "TRANSFORMER":
        return TransformerModel(
            d_model=cfg.d_model, nhead=cfg.nhead, num_layers=cfg.num_layers,
            window_l=cfg.window_l, **common,
        )
    raise ValueError(f"未知模型类型: {cfg.model_type}")


# ---- 多任务损失 ----

def class_weights(y_labels: np.ndarray) -> np.ndarray:
    """逆频率类别权重（UP/FLAT/DOWN 顺序）。"""
    counts = np.array([
        (y_labels == lab).sum() for lab in LABELS
    ], dtype=float)
    counts[counts == 0] = 1.0
    w = counts.sum() / (len(counts) * counts)
    return w.astype(np.float32)


def multitask_loss(logits, quantiles, y_cls, y_ret, cw, quantiles_levels=QUANTILES):
    """加权 CE + 0.5 × pinball（多步路径版）。

    y_cls: (B,) long；y_ret: (B,) 或 (B, h) 逐日累计收益路径；
    quantiles: (B, Q) 或 (B, h, Q)（h 步 × 分位）。
    多步时 pinball 对全部 (步, 分位) 求平均——模型同时学习
    "未来 1..h 日逐日累计收益"的分布，供走势路径可视化。
    """
    import torch

    ce = torch.nn.functional.cross_entropy(logits, y_cls, weight=cw)
    if y_ret.dim() == 1:
        y_ret = y_ret.unsqueeze(-1)                        # (B, 1)
    e = y_ret.unsqueeze(-1) - quantiles                    # (B, h, Q)
    pin = 0.0
    for i, q in enumerate(quantiles_levels):
        pin = pin + torch.maximum(q * e[..., i], (q - 1) * e[..., i]).mean()
    pin = pin / len(quantiles_levels)
    return ce + 0.5 * pin


# ---- 训练 ----

def train_dl_model(
    model,
    Xtr_seq, Xtr_sca, ytr_cls, ytr_ret, str_idx,
    Xva_seq, Xva_sca, yva_cls, yva_ret, sva_idx,
    *,
    class_w: np.ndarray,
    epochs: int = 80,
    batch_size: int = 1024,
    lr: float = 1e-3,
    patience: int = 6,
    seed: int = SEED,
    device: str = "cpu",
    verbose: bool = True,
) -> dict:
    """早停训练（val 损失 = 加权 CE + 0.5×pinball）。返回 history。"""
    import torch

    torch.manual_seed(seed)
    np.random.seed(seed)
    model = model.to(device)

    def _t(a, dt):
        return torch.as_tensor(a, dtype=dt, device=device)

    batches = [
        (_t(Xtr_seq[i:i + batch_size], torch.float32), _t(Xtr_sca[i:i + batch_size], torch.float32),
         _t(ytr_cls[i:i + batch_size], torch.long), _t(ytr_ret[i:i + batch_size], torch.float32),
         _t(str_idx[i:i + batch_size], torch.long))
        for i in range(0, len(Xtr_seq), batch_size)
    ]
    Xva_seq_t = _t(Xva_seq, torch.float32)
    Xva_sca_t = _t(Xva_sca, torch.float32)
    yva_cls_t = _t(yva_cls, torch.long)
    yva_ret_t = _t(yva_ret, torch.float32)
    sva_t = _t(sva_idx, torch.long)
    cw_t = _t(class_w, torch.float32)

    opt = torch.optim.Adam(model.parameters(), lr=lr)
    best_val, best_state, bad = float("inf"), None, 0
    history = []
    for epoch in range(epochs):
        model.train()
        perm = np.random.permutation(len(batches))
        running = 0.0
        for bi in perm:
            xs, xc, yc, yr, si = batches[bi]
            opt.zero_grad()
            logits, q = model(xs, xc, si)
            loss = multitask_loss(logits, q, yc, yr, cw_t)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            opt.step()
            running += float(loss)
        model.eval()
        with torch.no_grad():
            logits, q = model(Xva_seq_t, Xva_sca_t, sva_t)
            val = float(multitask_loss(logits, q, yva_cls_t, yva_ret_t, cw_t))
        history.append({"epoch": epoch + 1, "train": running / len(batches), "val": val})
        if val < best_val - 1e-6:
            best_val, bad = val, 0
            best_state = copy.deepcopy(model.state_dict())
        else:
            bad += 1
            if bad >= patience:
                break
        if verbose and (epoch + 1) % 10 == 0:
            logger.info("  epoch %d: train=%.5f val=%.5f (best=%.5f)",
                        epoch + 1, history[-1]["train"], val, best_val)
    if best_state is not None:
        model.load_state_dict(best_state)
    return {"best_val": best_val, "epochs_run": len(history), "history": history}


def predict(model, X_seq, X_sca, s_idx, device: str = "cpu") -> tuple[np.ndarray, np.ndarray]:
    """返回 (labels (n,), probs (n,3) [UP,FLAT,DOWN], quantiles (n,3) [q05,q50,q95])。"""
    import torch

    model.eval()
    outs = []
    with torch.no_grad():
        for i in range(0, len(X_seq), 8192):
            logits, q = model(
                torch.as_tensor(X_seq[i:i + 8192], dtype=torch.float32, device=device),
                torch.as_tensor(X_sca[i:i + 8192], dtype=torch.float32, device=device),
                torch.as_tensor(s_idx[i:i + 8192], dtype=torch.long, device=device),
            )
            outs.append((logits.cpu().numpy(), q.cpu().numpy()))
    logits = np.concatenate([o[0] for o in outs])
    quants = np.concatenate([o[1] for o in outs])
    # logits 列顺序与 LABELS（UP, FLAT, DOWN）训练时一致（y_cls 编码 0/1/2）
    probs = _softmax(logits)
    labels = np.asarray(LABELS)[np.argmax(probs, axis=1)]
    return labels, probs, quants


def _softmax(x: np.ndarray) -> np.ndarray:
    x = x - x.max(axis=1, keepdims=True)
    e = np.exp(x)
    return e / e.sum(axis=1, keepdims=True)


# ---- 工件 ----

def save_artifact(model, cfg: DLConfig, scaler, metrics: dict, artifact_dir: str | Path,
                  seq_stats: tuple[np.ndarray, np.ndarray] | None = None) -> Path:
    """保存 {model.pt, config.json, scaler_stats.npz, metrics_summary.json}。

    scaler: 标量特征 FoldScaler（mean_/std_）；
    seq_stats: (mean, std) 序列特征统计量（训练段、全时间步）——推理侧与
    训练侧共用同一标准化（规约十二-8 工件一致性）。
    """
    import torch

    d = Path(artifact_dir)
    d.mkdir(parents=True, exist_ok=True)
    torch.save(model.state_dict(), d / "model.pt")
    (d / "config.json").write_text(
        json.dumps(asdict(cfg), ensure_ascii=False, indent=1), encoding="utf-8"
    )
    if seq_stats is not None:
        np.savez(d / "scaler_stats.npz", mean=scaler.mean_, std=scaler.std_,
                 seq_mean=seq_stats[0], seq_std=seq_stats[1])
    else:
        np.savez(d / "scaler_stats.npz", mean=scaler.mean_, std=scaler.std_)
    (d / "metrics_summary.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=1, default=str), encoding="utf-8"
    )
    logger.info("工件保存: %s", d)
    return d


def load_artifact(artifact_dir: str | Path):
    """加载工件：返回 (model, cfg, mean, std, seq_mean, seq_std)。"""
    import torch

    d = Path(artifact_dir)
    cfg = DLConfig(**json.loads((d / "config.json").read_text(encoding="utf-8")))
    model = build_model(cfg)
    model.load_state_dict(torch.load(d / "model.pt", map_location="cpu"))
    model.eval()
    stats = np.load(d / "scaler_stats.npz")
    seq_mean = stats["seq_mean"] if "seq_mean" in stats else None
    seq_std = stats["seq_std"] if "seq_std" in stats else None
    return model, cfg, stats["mean"], stats["std"], seq_mean, seq_std
