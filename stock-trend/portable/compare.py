"""Select a classifier on 2021–22 only. Keep the test labels out of model selection."""

import numpy as np
import torch
from prepare import prepare
from train import H, f1, fit


def policy(pr, actual, prior):
    best = (-np.inf, -np.inf)
    for e in np.arange(-0.5, 1.61, 0.05):
        adj = prior**e
        hat = (pr / adj).argmax(1)
        score = ((actual == hat).mean(), f1(actual, hat))
        if score > best:
            best = score
            chosen = adj.copy()
    return chosen, best


def report(probs, y, train, val):
    for j, h in enumerate(H):
        prior = np.bincount(y[train, j], minlength=3) / train.sum()
        vals = probs[val, j]
        adj, best = policy(vals, y[val, j], prior)
        print(
            "validation h",
            h,
            "raw",
            float((vals.argmax(1) == y[val, j]).mean()),
            "best",
            best,
            "adjust",
            adj,
            "flat",
            np.mean(y[val, j] == 1),
        )


def prep():
    meta, x, y, sigma = prepare(extended=True)
    train = (meta.d10 < "2021").to_numpy()
    val = ((meta.date >= "2021") & (meta.d10 < "2023")).to_numpy()
    c = (y[:, :, 0] > 0.5).astype(int) * 2 + (np.abs(y[:, :, 0]) <= 0.5)
    return meta, x, y, c, train, val


def setup(x, y, c, train, val):
    mu, sd = x[train].mean(0), x[train].std(0)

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
    return mu, sd, inputs


def proba(z):
    p = np.exp(z[:, :, :3])
    return p / p.sum(2, keepdims=True)


def main():
    print(torch.cuda.get_device_name())
    meta, x, y, c, full, val = prep()
    for first, width in [
        (None, 47),
        (None, 83),
        (None, 36),
        ("2015", 47),
        ("2017", 47),
        ("2015", 36),
        ("2017", 36),
    ]:
        train = full if first is None else full & (meta.date >= first).to_numpy()
        arr = x[:, :width] if width != 36 else x[:, 47:]
        _, _, inputs = setup(arr, y, c, train, val)
        preds = []
        for seed in (23, 47, 89, 137, 251):
            z, _ = fit(*inputs, seed, False)
            preds.append(z)
        p = proba(np.mean(preds, axis=0))
        if first is None:
            print("width", width)
        else:
            print("width", first, width)
        report(p, c, train, val)


if __name__ == "__main__":
    main()
