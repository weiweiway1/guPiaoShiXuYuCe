'use strict'
// Rows are ordered by valid trading observation, not calendar day.
// This function runs unchanged in the training exporter and the browser.
function features(rows, t) {
  if (t < 60 || t >= rows.length) throw RangeError('需要 61 根有效日线')
  const x = []
  let sum = 0,
    squares = 0,
    ranges = 0,
    flow = 0,
    market = 0,
    risk = 0,
    pos = 0,
    overnight = 0
  for (let k = 1; k <= 60; ++k) {
    const [, o, h, l, c, v, m] = rows[t - k + 1]
    const prev = rows[t - k][4],
      r = Math.log(c / prev)
    sum += r
    squares += r * r
    ranges += Math.log(h / l)
    flow += Math.log(v)
    market += m
    risk += m * m
    pos += h === l ? 0 : (2 * c - h - l) / (h - l)
    overnight += Math.log(o / prev)
    if ([1, 3, 5, 10, 20, 60].includes(k)) {
      x.push(
        sum / Math.sqrt(k),
        Math.sqrt(squares / k),
        ranges / k,
        flow / k,
        market / Math.sqrt(k),
        Math.sqrt(risk / k),
        pos / k,
        overnight / Math.sqrt(k),
      )
    }
  }
  const sigma = Math.sqrt(Math.max(0, (squares - (sum * sum) / 60) / 59))
  for (let j = 3; j < 48; j += 8) x[j] -= flow / 60
  x.splice(43, 1) // relative volume is identically zero at k=60
  if (sigma < 1e-10) throw RangeError('最近 60 个有效日价格变化不足，无法确定震荡边界')
  return { x, sigma }
}

if (typeof module !== 'undefined') module.exports = { features }
