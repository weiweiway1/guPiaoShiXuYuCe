"""Freeze the input universe using only pre-2021 quality checks."""

import json
import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent


def prepare(*, extended=False):
    df = pd.read_parquet(ROOT / "artifact/parquet/quotes.parquet").sort_values(
        ["asset_code", "trade_date"]
    )
    assert not df.duplicated(["asset_code", "trade_date"]).any()
    df.trade_date = df.trade_date.astype(str)
    quotes = df.loc[df.close.notna() & (df.suspended == 0)].copy()
    assert (quotes[["open", "high", "low", "close", "volume"]] > 0).all().all()
    info = (ROOT / "deploy/mysql/init/02-seed-stock_dict.sql").read_text(encoding="utf8")
    lookup = {c: (n, i) for c, n, i in re.findall(r"\('(\d{6})', '([^']+)', '([^']+)'", info)}
    market = quotes.query("asset_code=='HS300'").set_index("trade_date").close
    quotes["m"] = quotes.trade_date.map(np.log(market).diff().fillna(0))
    assert quotes.m.notna().all()
    assets = {}
    for code, g in quotes.groupby("asset_code"):
        if code == "HS300":
            continue
        mismatch = (g.close.pct_change() * 100 - g.pct_chg).abs() > 0.01
        if (mismatch & (g.trade_date < "2021")).any():
            print("excluded", code, "discrepancies:", mismatch.sum())
            continue
        name, industry = lookup[code]
        assets[code] = {
            "name": name,
            "industry": industry,
            "rows": g[["trade_date", "open", "high", "low", "close", "volume", "m"]].values.tolist(),
        }
    (BASE / "quotes.json").write_text(
        json.dumps({"assets": assets}, ensure_ascii=False, separators=(",", ":"), allow_nan=False),
        encoding="utf8",
    )
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "samples.bin"
        cmd = ["node", "export.cjs", path]
        if extended:
            cmd.append("--extended")
        subprocess.run(cmd, check=True, cwd=BASE)
        raw = np.fromfile(path, dtype="=f8").reshape(-1, 92 if extended else 56)
    assert np.isfinite(raw).all()
    origins = []
    for code, t in raw[:, :2].astype(int):
        rows = assets[f"{code:06}"]["rows"]
        origins.append([f"{code:06}", t] + [rows[t + i][0] for i in (0, 1, 5, 10)])
    meta = pd.DataFrame(origins, columns=["code", "t", "date", "d1", "d5", "d10"])
    return meta, raw[:, 9:], raw[:, 3:9].reshape(-1, 3, 2), raw[:, 2]


if __name__ == "__main__":
    m, x, y, s = prepare()
    print(m.describe(include="all"), x.shape, y.shape, s.min())
