// Portable inference uses only the exported weights. No Python server or external API.
function forward(model, x) {
  const input = x.map((v, i) => Math.min(5, Math.max(-5, (v - model.mu[i]) / model.sd[i])))
  if (input.length !== model.mu.length || !input.every(Number.isFinite)) throw Error('输入特征不完整')
  let sum
  for (const { layers } of model.nets) {
    let a = input
    layers.forEach(({ w, b }, l) => {
      a = w.map((row, i) => {
        let y = b[i]
        for (let k = 0; k < a.length; k++) y += row[k] * a[k]
        return l === layers.length - 1 ? y : Math.tanh(y)
      })
    })
    if (!sum) sum = a
    else a.forEach((v, i) => (sum[i] += v))
  }
  return sum.map((v) => v / model.nets.length)
}

function predict(model, rows, t, index) {
  const { x, sigma } = features(rows, t, index)
  const z = forward(model, x)
  return [1, 5, 10].map((h, j) => {
    const raw = z.slice(j * 7, j * 7 + 3).map((v) => Math.exp(v))
    const total = raw.reduce((a, b) => a + b)
    const pr = raw.map((v) => v / total)
    const scores = pr.map((v, k) => v / model.adjust[j][k])
    const byHit = pr.map((v, k) => v / model.accuracyAdjust[j][k])
    const accurate = byHit.indexOf(Math.max(...byHit))
    const label = scores.indexOf(Math.max(...scores))
    const limits = z
      .slice(j * 7 + 3, j * 7 + 6)
      .sort((a, b) => a - b)
      .map((q) => q * sigma * Math.sqrt(h))
    const [lo, mid, hi] = limits.map((v) => rows[t][4] * Math.exp(v))
    return {
      h,
      lo,
      mid,
      hi,
      pr,
      label,
      accurate,
      limits,
      threshold: 0.5 * sigma * Math.sqrt(h),
      range: Math.exp(z[7 * j + 6]) - 1e-5,
    }
  })
}
