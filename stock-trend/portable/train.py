"""Multi-scale temporal network. Labels never cross a split. All fitting is on CUDA."""

import copy
import json
import time

import numpy as np
import torch
from prepare import BASE, prepare
from torch import nn
from torch.nn import functional as F

H = (1, 5, 10)


def f1(y, p):
    cm = np.bincount(y * 3 + p, minlength=9).reshape(3, 3)
    return (2 * cm.diagonal() / np.maximum(cm.sum(1) + cm.sum(0), 1)).mean()


def export(net):
    return [{"w": m.weight.tolist(), "b": m.bias.tolist()} for m in net if isinstance(m, nn.Linear)]


def fit(X, Y, C, train, val, seed, linear):
    torch.manual_seed(seed)
    net = (
        nn.Sequential(nn.Linear(X.shape[1], 21))
        if linear
        else nn.Sequential(
            nn.Linear(X.shape[1], 64),
            nn.Tanh(),
            nn.Dropout(0.2),
            nn.Linear(64, 32),
            nn.Tanh(),
            nn.Linear(32, 21),
        )
    ).cuda()
    opt = torch.optim.AdamW(
        net.parameters(), lr=0.008 if linear else 0.003, weight_decay=0.02, fused=True
    )
    levels = torch.tensor([0.05, 0.5, 0.95], device="cuda")

    def loss(idx):
        z = net(X[idx]).view(-1, 3, 7)
        err = Y[idx, :, 0:1] - z[:, :, 3:6]
        quant = torch.maximum(levels * err, (levels - 1) * err).mean()
        return (
            F.cross_entropy(z[:, :, :3].flatten(0, 1), C[idx].flatten())
            + 0.35 * quant
            + 0.4 * F.smooth_l1_loss(z[:, :, 6], Y[idx, :, 1], beta=0.35)
        )

    best, epoch0 = 1e9, 0
    hist = []
    for epoch in range(1, 61):
        net.train()
        for ix in train[torch.randperm(len(train), device="cuda")].split(2048):
            opt.zero_grad(set_to_none=True)
            cost = loss(ix)
            cost.backward()
            opt.step()
        net.eval()
        with torch.no_grad():
            v = loss(val).item()
            hist.append(v)
            if v < best:
                best, epoch0, params = v, epoch, copy.deepcopy(net.state_dict())
            if epoch - epoch0 >= 9:
                break
    net.load_state_dict(params)
    print("linear" if linear else "MLP", seed, epoch0, best)
    with torch.no_grad():
        return net(X).view(-1, 3, 7).cpu().numpy(), {
            "layers": export(net),
            "seed": seed,
            "epoch": epoch0,
            "validation": hist,
        }


def decision(probs, prior, val, actual):
    # Same calibration grid for the linear and nonlinear models.
    def score(exponent):
        return f1(actual[val], np.argmax(probs[val] / prior**exponent, 1))

    power = max(np.arange(0, 1.61, 0.05), key=score)
    return (probs / prior**power).argmax(1), power


def summarize(y, labels):
    return {
        "accuracy": float((y == labels).mean()),
        "macroF1": float(f1(y, labels)),
        "cm": np.bincount(y * 3 + labels, minlength=9).reshape(3, 3).tolist(),
    }


def main():
    start = time.time()
    device = torch.cuda.get_device_name()
    print("CUDA", device)
    meta, x, y, sigma = prepare()
    train = (meta.d10 < "2021").to_numpy()
    val = ((meta.date >= "2021") & (meta.d10 < "2023")).to_numpy()
    test = (meta.date >= "2023").to_numpy()
    assert (meta.date[train] < "2021").all() and meta.d10[val].max() < meta.date[test].min()
    mu, sd = x[train].mean(0), x[train].std(0)
    c = (y[:, :, 0] > 0.5).astype(int) * 2 + (np.abs(y[:, :, 0]) <= 0.5)

    def gpu(v):
        return torch.as_tensor(v, device="cuda")

    z = y.copy()
    z[:, :, 1] = np.log(z[:, :, 1] * 100 + 1e-5)
    inputs = (
        gpu(((x - mu) / sd).clip(-5, 5).astype("f")),
        gpu(z.astype("f")),
        gpu(c),
        gpu(np.flatnonzero(train)),
        gpu(np.flatnonzero(val)),
    )
    stats = {
        "device": device,
        "torch": str(torch.__version__),
        "counts": [int(i.sum()) for i in (train, val, test)],
        "metrics": [],
    }
    model = {
        "accuracyAdjust": [],
        "mu": mu.tolist(),
        "sd": sd.tolist(),
        "nets": [],
        "adjust": [],
        "metrics": stats,
    }
    linear, _ = fit(*inputs, 42, True)
    out = []
    for seed in (23, 47, 89, 137, 251):
        pred, weights = fit(*inputs, seed, False)
        model["nets"].append(weights)
        out.append(pred)
    pred = np.mean(out, axis=0)
    frame = meta[test].copy()
    for j, h in enumerate(H):
        actual = c[:, j]
        prior = np.bincount(actual[train], minlength=3) / train.sum()
        report = {"h": h}
        for name, raw in [("linear", linear), ("net", pred)]:
            pr = np.exp(raw[:, j, :3])
            pr /= pr.sum(1, keepdims=True)
            labels, power = decision(pr, prior, val, actual)
            report[name] = summarize(actual[test], labels[test])
            frame[f"{name}{h}"] = labels[test]
        model["adjust"].append((prior**power).tolist())

        # Secondary policy for users who value overall hit rate.
        def acc_score(e, pr=pr, prior=prior, actual=actual):
            chosen = (pr[val] / prior**e).argmax(1)
            return (float((chosen == actual[val]).mean()), f1(actual[val], chosen))

        power_acc = max(np.arange(-0.5, 1.61, 0.05), key=acc_score)
        model["accuracyAdjust"].append((prior**power_acc).tolist())
        conservative = (pr / prior**power_acc).argmax(1)
        report["accurate"] = summarize(actual[test], conservative[test])
        report["raw"] = summarize(actual[test], pr[test].argmax(1))
        report["highCount"] = int((pr[test].max(1) >= 0.50).sum())
        high = test & (pr.max(1) >= 0.50)
        report["high"] = summarize(actual[high], pr[high].argmax(1))
        frame[f"accurate{h}"] = conservative[test]
        report["powerAcc"] = power_acc
        report["power"] = power
        report["flat"] = summarize(actual[test], np.ones(test.sum(), dtype=int))
        momentum = np.where(
            x[test, 16] > 0.5 * sigma[test], 2, np.where(x[test, 16] < -0.5 * sigma[test], 0, 1)
        )
        report["momentum"] = summarize(actual[test], momentum)
        q = np.sort(pred[:, j, 3:6], axis=1)
        report["coverage"] = float(
            ((q[test, 0] <= y[test, j, 0]) & (q[test, 2] >= y[test, j, 0])).mean()
        )
        frame[f"y{h}"] = actual[test]
        frame[f"ret{h}"] = y[test, j, 0] * sigma[test] * np.sqrt(h)
        for k, name in enumerate(["down", "flat", "up"]):
            frame[f"{name}{h}"] = pr[test, k]
            frame[f"q{k}_{h}"] = q[test, k] * sigma[test] * np.sqrt(h)
        target = y[test, j, 1] * 100
        frame[f"range{h}"] = target
        for label, est in [
            ("ma5", 100 * x[test, 18]),
            ("ma20", 100 * x[test, 34]),
            ("linear", np.exp(linear[test, j, 6]) - 1e-5),
            ("net", np.exp(pred[test, j, 6]) - 1e-5),
        ]:
            report[label + "MAE"] = float(np.abs(est - target).mean())
            frame[f"{label}Range{h}"] = est
        print(h, report)
        stats["metrics"].append(report)
        scores = []
        for _, g in frame.groupby("code"):
            for i, k in enumerate(["down", "flat", "up"]):
                idx = g[f"y{h}"] == i
                n = idx.sum()
                scores.append((g[k + str(h)].rank()[idx].sum() - n * (n + 1) / 2) / n / (len(g) - n))
        report["macroAuc"] = float(np.mean(scores))
    stats["peakMiB"] = torch.cuda.max_memory_allocated() / 2**20
    print(stats["counts"], time.time() - start)
    frame.to_csv(
        BASE / "test.csv.gz",
        index=False,
        float_format="%.10g",
        compression={"method": "gzip", "mtime": 0},
    )
    for name, item in [("model", model), ("metrics", stats)]:
        (BASE / (name + ".json")).write_text(
            json.dumps(item, ensure_ascii=False, allow_nan=False), encoding="utf8"
        )


if __name__ == "__main__":
    main()
