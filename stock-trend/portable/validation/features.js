// Additional variables belong only to the validation study.
const { features: baseFeatures } = require('../features.js')
function features(rows, t) {
  const { x, sigma } = baseFeatures(rows, t)
  // Relative scales help distinguish a quiet period after a volatility spike
  // from a genuine break out of the previous trading range.
  if (!(sigma > 1e-9)) throw Error('最近 60 个有效日的波动率为零')
  const rel = []
  for (const j of [0, 8, 16, 24, 32]) {
    rel.push(
      x[j] / sigma,
      x[j + 1] / sigma,
      x[j + 2] / sigma,
      x[j + 7] / sigma,
      (x[j] - x[j + 4]) / sigma,
      x[j + 2] / Math.max(0.0001, x[42]),
    )
  }
  let abs = 0,
    posRisk = 0,
    max = 0,
    peak = -Infinity,
    low = Infinity
  for (let j = t - 59; j <= t; j++) {
    const r = Math.log(rows[j][4] / rows[j - 1][4]) / sigma
    abs += Math.abs(r)
    posRisk += Math.max(r, 0) ** 2
    max = Math.max(max, Math.abs(r))
    peak = Math.max(peak, rows[j][4])
    low = Math.min(low, rows[j][4])
  }
  rel.push(
    abs / 60,
    posRisk / 60,
    max,
    Math.log(rows[t][4] / peak) / sigma,
    Math.log(rows[t][4] / low) / sigma,
    Math.log(sigma),
  )
  return { x: x.concat(rel), sigma }
}

if (typeof module !== 'undefined') module.exports = { features }
