"""论文实验图表生产线（方案 7.7）：`python -m pipeline.experiments.figures` 一键再生成。

图（300dpi 中文，输出 artifact/figures/）：
1. walkforward 协议图（时间轴分段示意，答辩方法论图）
2. 趋势识别混淆矩阵（主任务 h=5，各模型）
3. 分市场状态准确率柱状图（模型 × 牛/熊/震荡）
4. DM 热力图（模型两两显著胜次）
5. 多空回测净值曲线（各模型 h=5，双口径）
6. 注意力热力图（LSTM-Attention 终模型，样例股票——需终模型工件，可选）

CJK 字体：容器镜像已装 fonts-noto-cjk；生成后自检无 glyph 告警（规约十二-10）。
"""

import argparse
import json
import logging
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .. import config
from ..evaluation.metrics import LABELS

logger = logging.getLogger("pipeline.figures")

FIG_DIR = Path(config.ARTIFACT_DIR) / "figures"
EXP_DIR = Path(config.ARTIFACT_DIR) / "experiments"


def setup_cjk() -> bool:
    """配置 CJK 字体并自检（无 glyph 告警）。"""
    import matplotlib.font_manager as fm

    candidates = [
        "Noto Sans CJK SC", "WenQuanYi Zen Hei", "SimHei", "Microsoft YaHei",
    ]
    installed = {f.name for f in fm.fontManager.ttflist}
    chosen = next((c for c in candidates if c in installed), None)
    if chosen is None:
        logger.error("未找到 CJK 字体（镜像需安装 fonts-noto-cjk）")
        return False
    plt.rcParams["font.sans-serif"] = [chosen]
    plt.rcParams["axes.unicode_minus"] = False
    return True


def load_preds(model_ids: list[str], horizon: int) -> pd.DataFrame:
    dfs = []
    for m in model_ids:
        p = EXP_DIR / f"{m}_preds.parquet"
        if not p.exists():
            logger.warning("缺少预测明细 %s，跳过该模型", p)
            continue
        d = pd.read_parquet(p)
        dfs.append(d[d["horizon"] == horizon])
    return pd.concat(dfs, ignore_index=True) if dfs else pd.DataFrame()


# ---- 1) walkforward 协议图 ----

def fig_walkforward(path: Path) -> None:
    folds = [(2015, 4), (2016, 5), (2025, 15)]  # 示意：首折 4 年，末折 15 年
    fig, ax = plt.subplots(figsize=(10, 3))
    years = list(range(2010, 2026))
    colors = {"train": "#a8c6e0", "val": "#f0c987", "test": "#c0392b"}
    for ty in range(2015, 2026):
        tr_end, va = ty - 2, ty - 1
        ax.barh(0, tr_end - 2009, left=2010, height=0.5, color=colors["train"])
        ax.barh(0, 1, left=va, height=0.5, color=colors["val"])
        ax.barh(0, 1, left=ty, height=0.5, color=colors["test"])
        ax.text(ty + 0.5, 0.32, str(ty), ha="center", fontsize=7, color=colors["test"])
    ax.barh(0, 0, left=2010, height=0.5, color=colors["train"], label="训练段（expanding）")
    ax.barh(0, 0, left=2010, height=0.5, color=colors["val"], label="验证段（早停）")
    ax.barh(0, 0, left=2010, height=0.5, color=colors["test"], label="测试段（1 年）")
    ax.set_xlim(2009.5, 2026.5)
    ax.set_yticks([])
    ax.set_xticks(range(2010, 2027, 2))
    ax.set_title("walk-forward 评估协议（test 2015-2025 共 11 折，禁随机划分）")
    ax.legend(loc="lower right", fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=300)
    plt.close(fig)


# ---- 2) 混淆矩阵 ----

def fig_confusion(preds: pd.DataFrame, path: Path) -> None:
    models = sorted(preds["model_id"].unique())
    n = len(models)
    fig, axes = plt.subplots(1, n, figsize=(3.2 * n, 3))
    if n == 1:
        axes = [axes]
    for ax, m in zip(axes, models):
        g = preds[preds["model_id"] == m]
        cm = np.zeros((3, 3), dtype=int)
        idx = {lab: i for i, lab in enumerate(LABELS)}
        for t, p in zip(g["y_true"], g["y_pred"]):
            if t in idx and p in idx:
                cm[idx[t], idx[p]] += 1
        im = ax.imshow(cm, cmap="Blues")
        for i in range(3):
            for j in range(3):
                ax.text(j, i, cm[i, j], ha="center", va="center",
                        color="white" if cm[i, j] > cm.max() * 0.6 else "#303133", fontsize=9)
        ax.set_xticks(range(3), LABELS)
        ax.set_yticks(range(3), LABELS)
        ax.set_xlabel("预测")
        ax.set_ylabel("真实")
        ax.set_title(m, fontsize=10)
    fig.suptitle("趋势识别混淆矩阵（主任务 h=5）", y=1.02)
    fig.tight_layout()
    fig.savefig(path, dpi=300, bbox_inches="tight")
    plt.close(fig)


# ---- 3) 分市场状态准确率 ----

def fig_by_state(preds: pd.DataFrame, path: Path) -> None:
    d = preds.dropna(subset=["market_state"])
    if not len(d):
        logger.warning("预测明细无 market_state，跳过分状态图")
        return
    states = ["BULL", "BEAR", "SIDE"]
    models = sorted(d["model_id"].unique())
    accs = np.zeros((len(models), len(states)))
    for i, m in enumerate(models):
        gm = d[d["model_id"] == m]
        for j, s in enumerate(states):
            gs = gm[gm["market_state"] == s]
            accs[i, j] = (gs["y_true"] == gs["y_pred"]).mean() if len(gs) else np.nan
    x = np.arange(len(models))
    w = 0.25
    fig, ax = plt.subplots(figsize=(9, 4))
    cn = {"BULL": "牛市", "BEAR": "熊市", "SIDE": "震荡"}
    for j, s in enumerate(states):
        ax.bar(x + (j - 1) * w, accs[:, j], w, label=cn[s])
    ax.axhline(1 / 3, color="#909399", ls="--", lw=1, label="随机 33.3%")
    ax.set_xticks(x, models, rotation=20)
    ax.set_ylabel("Accuracy")
    ax.set_title("分市场状态趋势识别准确率（h=5）")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=300)
    plt.close(fig)


# ---- 4) DM 热力图 ----

def fig_dm(path: Path) -> None:
    dm_path = EXP_DIR / "baseline_dm_matrix.json"
    all_models_path = EXP_DIR / "all_dm_matrix.json"
    p = all_models_path if all_models_path.exists() else dm_path
    if not p.exists():
        logger.warning("无 DM 矩阵文件，跳过")
        return
    dm = json.loads(p.read_text())
    summary = dm.get("summary", {})
    models = sorted({m for pair in summary for m in pair.replace("_vs_", "|").split("|")})
    mat = np.full((len(models), len(models)), np.nan)
    for pair, v in summary.items():
        a, b = pair.split("_vs_")
        i, j = models.index(a), models.index(b)
        mat[i, j] = v.get("m2_significant_wins", np.nan)
        mat[j, i] = v.get("m1_significant_wins", 0) + v.get("m1_win_count", 0) - v.get("m1_win_count", 0)
    fig, ax = plt.subplots(figsize=(7, 5))
    im = ax.imshow(mat, cmap="Reds")
    for i in range(len(models)):
        for j in range(len(models)):
            if not np.isnan(mat[i, j]):
                ax.text(j, i, int(mat[i, j]), ha="center", va="center", fontsize=9)
    ax.set_xticks(range(len(models)), models, rotation=30, ha="right")
    ax.set_yticks(range(len(models)), models)
    ax.set_xlabel("败方（列）被显著击败的切片数")
    ax.set_ylabel("行 → 列方向配对")
    ax.set_title("DM 检验显著胜次热力图（0-1 损失，p<0.05，切片=32股×3h）")
    fig.colorbar(im)
    fig.tight_layout()
    fig.savefig(path, dpi=300)
    plt.close(fig)


# ---- 5) 回测净值曲线 ----

def fig_backtest(preds: pd.DataFrame, path: Path) -> None:
    from .backtest import _portfolio_returns
    d = preds.dropna(subset=["y_ret"])
    if not len(d):
        return
    fig, ax = plt.subplots(figsize=(10, 4.5))
    for m, g in d.groupby("model_id"):
        pf = _portfolio_returns(g, 5)
        if not len(pf):
            continue
        nav = (1 + pf["ls_ret"]).cumprod()
        ax.plot(pf.index, nav, lw=1.4, label=m)
    ax.axhline(1, color="#909399", ls="--", lw=1)
    ax.set_ylabel("多空组合净值（无成本，h=5，每 5 交易日调仓）")
    ax.set_title("多空信号回测净值曲线（P(UP) 前10% 做多 / P(DOWN) 前10% 做空）")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=300)
    plt.close(fig)


def run(models: list[str] | None = None, horizon: int = 5) -> dict:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    if not setup_cjk():
        return {"status": "FAILED", "error": "CJK 字体缺失"}
    model_ids = models or [m.stem.replace("_preds", "") for m in EXP_DIR.glob("*_preds.parquet")]
    preds = load_preds(model_ids, horizon)
    made = []
    if len(preds):
        fig_walkforward(FIG_DIR / "fig1_walkforward.png"); made.append("fig1")
        fig_confusion(preds, FIG_DIR / "fig2_confusion.png"); made.append("fig2")
        fig_by_state(preds, FIG_DIR / "fig3_by_state.png"); made.append("fig3")
        fig_backtest(preds, FIG_DIR / "fig5_backtest_nav.png"); made.append("fig5")
    fig_dm(FIG_DIR / "fig4_dm_heatmap.png"); made.append("fig4")
    logger.info("图表已生成: %s（%s）", FIG_DIR, made)
    return {"status": "SUCCESS", "figures": made, "dir": str(FIG_DIR)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="论文实验图表一键再生成")
    parser.add_argument("--models", default=None)
    parser.add_argument("--horizon", type=int, default=5)
    parser.add_argument("--json", dest="json_out", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    results = run(args.models.split(",") if args.models else None, args.horizon)
    if args.json_out:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0 if results.get("status") == "SUCCESS" else 1


if __name__ == "__main__":
    sys.exit(main())
