import { finite, format } from './market.js'

export const trend = t => ({ UP:'上涨', DOWN:'下跌', FLAT:'震荡' })[t] || '—'
export const percent = v => finite(v) ? format(v * 100, 2, '%', true) : '—'
export const priceAt = (base, logReturn) => +(base * Math.exp(logReturn)).toFixed(2)

// 与 pipeline/features/builder.py 一致，等于阈值时归入震荡。
export function actualTrend(ret, sigma, horizon) {
  if (![ret, sigma, horizon].every(finite) || sigma < 0 || horizon <= 0) return null
  const limit = .5 * sigma * Math.sqrt(horizon)
  return ret > limit ? 'UP' : ret < -limit ? 'DOWN' : 'FLAT'
}

export function stateBands(dates, states) {
  const colors = { BULL:'#e548550f', BEAR:'#009b790f' }
  const segments = []
  for (let first = 0; first < states.length;) {
    let next = first + 1
    while (next < states.length && states[next] === states[first]) next++
    const color = colors[states[first]]
    if (color) segments.push([
      { xAxis:dates[first], itemStyle:{ color } },
      { xAxis:dates[Math.min(next, dates.length - 1)] },
    ])
    first = next
  }
  return segments
}
