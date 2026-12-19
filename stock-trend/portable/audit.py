"""Recompute labels from raw daily observations and compare them to the evaluation file."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent


def main():
    original = pd.read_parquet(BASE.parent / "artifact/parquet/quotes.parquet")
    original.trade_date = original.trade_date.astype(str)
    assert not original.duplicated(["asset_code", "trade_date"]).any()
    valid = original.loc[(original.suspended == 0) & original.close.notna()].sort_values("trade_date")
    test = pd.read_csv(BASE / "test.csv.gz", dtype={"code": str})
    stats = json.loads((BASE / "metrics.json").read_text(encoding="utf8"))
    assert not test.duplicated(["code", "date"]).any()
    assert len(test) == 28806 and test.code.nunique() == 31 and test.date.min() >= "2023"
    counts = np.zeros(3, dtype=int)
    excluded = []
    for code, frame in valid.groupby("asset_code"):
        if code == "HS300":
            continue
        mismatch = (frame.close.pct_change() * 100 - frame.pct_chg).abs() > 0.01
        if (mismatch & (frame.trade_date < "2021")).any():
            excluded.append(code)
            continue
        group = test[test.code == code]
        dates = frame.trade_date.to_numpy()
        possible = np.arange(60, len(frame) - 10)
        first, last = dates[possible], dates[possible + 10]
        counts += np.array(
            [(last < "2021").sum(), ((first >= "2021") & (last < "2023")).sum(), (first >= "2023").sum()]
        )
        idx = group.t.to_numpy()
        assert np.array_equal(idx, possible[first >= "2023"])
        assert np.array_equal(dates[idx], group.date)
        close = frame.close.to_numpy()
        vol = np.log(frame.close).diff().rolling(60).std().to_numpy()[idx]
        daily_range = 100 * np.log(frame.high / frame.low)
        for h in (1, 5, 10):
            assert np.array_equal(dates[idx + h], group[f"d{h}"])
            r = np.log(close[idx + h] / close[idx])
            limit = 0.5 * vol * np.sqrt(h)
            assert np.array_equal(np.where(r > limit, 2, np.where(r < -limit, 0, 1)), group[f"y{h}"])
            np.testing.assert_allclose(r, group[f"ret{h}"], atol=1e-9)
            realized = daily_range.rolling(h).mean().to_numpy()[idx + h]
            np.testing.assert_allclose(realized, group[f"range{h}"], atol=1e-7)
            trailing = daily_range.rolling(20).mean().to_numpy()[idx]
            np.testing.assert_allclose(trailing, group[f"ma20Range{h}"], atol=1e-7)
    assert excluded == ["300896"] and counts.tolist() == stats["counts"] == [78806, 14707, 28806]
    for row in stats["metrics"]:
        h = row["h"]
        for rule in ("net", "accurate", "linear"):
            cm = np.bincount(test[f"y{h}"] * 3 + test[rule + str(h)], minlength=9).reshape(3, 3)
            assert cm.tolist() == row[rule]["cm"]
            f1 = np.mean(2 * np.diag(cm) / (cm.sum(axis=0) + cm.sum(axis=1)))
            accuracy = np.trace(cm) / cm.sum()
            np.testing.assert_allclose([f1, accuracy], [row[rule]["macroF1"], row[rule]["accuracy"]])
        net = abs(test[f"netRange{h}"] - test[f"range{h}"]).mean()
        base = abs(test[f"ma20Range{h}"] - test[f"range{h}"]).mean()
        np.testing.assert_allclose([net, base], [row["netMAE"], row["ma20MAE"]])
        lo, hi = test[f"q0_{h}"], test[f"q2_{h}"]
        assert test[f"q1_{h}"].between(lo, hi).all()
        np.testing.assert_allclose(test[f"ret{h}"].between(lo, hi).mean(), row["coverage"])
        print(
            f"{h}d   balanced F1 {row['net']['macroF1']:.4f}   range MAE {net:.4f} pp   reduction {1-net/base:.2%}"
        )
    print(f"PASS   {len(test)} origins, {len(test)*3} targets")


if __name__ == "__main__":
    main()
