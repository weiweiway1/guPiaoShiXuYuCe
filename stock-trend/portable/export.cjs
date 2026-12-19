const { features } = require(
  process.argv.includes('--extended') ? './validation/features.js' : './features.js',
)
const { assets } = require('./quotes.json')
const data = []
for (const [code, { rows }] of Object.entries(assets)) {
  for (let t = 60; t + 10 < rows.length; t++) {
    const { x, sigma } = features(rows, t)
    const y = [+code, t, sigma]
    for (const h of [1, 5, 10]) {
      const ret = Math.log(rows[t + h][4] / rows[t][4])
      const range = rows.slice(t + 1, t + h + 1).reduce((s, r) => s + Math.log(r[2] / r[3]), 0) / h
      y.push(ret / (sigma * Math.sqrt(h)), range)
    }
    data.push(...y, ...x)
  }
}
require('fs').writeFileSync(process.argv[2], Buffer.from(new Float64Array(data).buffer))
