export const finite = (v) => v != null && v !== '' && Number.isFinite(Number(v))
export const tone = (v) => !finite(v) ? '' : v > 0 ? 'up' : v < 0 ? 'down' : ''

export function format(value, places = 2, suffix = '', signed = false) {
  if (!finite(value)) return '—'
  const n = Number(Number(value).toFixed(places))
  return (signed && n > 0 ? '+' : '') + n.toFixed(places) + suffix
}

export const change = (v, unit = '%') => format(v, 2, unit, true)

// 以数据快照为锚点，离线答辩时也能显示真实历史。使用 UTC 避免时区造成偏移。
export function dateBefore(end, months) {
  const d = new Date(end || Date.now())
  d.setUTCMonth(d.getUTCMonth() - months, 1)
  const last = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0))
  d.setUTCDate(Math.min(last.getUTCDate(), new Date(end || Date.now()).getUTCDate()))
  return d.toISOString().slice(0, 10)
}

// 新查询及组件卸载均使之前的回调失效，避免迟到的数据改写当前视图。
export function latestRequest() {
  let epoch = 0
  return () => {
    const ticket = ++epoch
    return () => ticket === epoch
  }
}
