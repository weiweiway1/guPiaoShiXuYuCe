"""Recompute every test origin in JavaScript and compare with the CUDA export."""

import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

base = Path(__file__).resolve().parent
df = pd.read_csv(base / "test.csv.gz", dtype={"code": str})
script = (
    (base / "features.js").read_text(encoding="utf8")
    + "\n"
    + (base / "inference.js").read_text(encoding="utf8")
    + "\nconst fs=require('fs'), model=require('./model.json')\nconst data=require('./quotes.json').assets\nlet out=[]\nfor (const [id,t,day] of JSON.parse(fs.readFileSync(0,'utf8'))) {\n  const rows=data[id].rows\n  if(rows[t][0]!==day) throw Error('origin mismatch')\n  for(const p of predict(model,rows,t,id)){\n    out.push(...p.pr,p.label,p.accurate,p.range,...p.limits)\n  }\n}\nprocess.stdout.write(Buffer.from(new Float64Array(out).buffer))\n"
)
queries = df[["code", "t", "date"]].to_json(orient="values")
raw = subprocess.check_output(["node", "-e", script], input=queries.encode(), cwd=base)
cols = []
for h in ["1", "5", "10"]:
    cols.extend(
        [k + h for k in ["down", "flat", "up", "net", "accurate", "netRange", "q0_", "q1_", "q2_"]]
    )
expected = df[cols].values
actual = np.frombuffer(raw, dtype="=f8").reshape(expected.shape)
print("origins:", len(df), "horizons:", len(df) * 3, "max error:", np.abs(actual - expected).max())
np.testing.assert_allclose(actual, expected, rtol=2e-05, atol=2e-05)
