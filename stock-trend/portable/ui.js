const $ = (s) => document.querySelector(s)
const root = $('#app'),
  panel = $('#panel')
const localEngine = SERVER
  ? null
  : createMarket(DATA, MODEL.metrics, async (items) =>
      items.map(({ id, rows }) => predict(MODEL, rows, 60, +id)),
    )
let catalog,
  view,
  session = '',
  requestNo = 0,
  charts = [],
  noticeTimer
const state = { page: 0, id: '', day: '', n: 120, h: 5, reveal: false, sort: 'id' }
const log = []
const directions = ['下跌', '震荡', '上涨']
const colors = ['#197860', '#747e89', '#c24a40']
let accent = '#156b68'
const alt = '#ba752c',
  ink = '#172c38',
  muted = '#65727a',
  rule = '#e5e9e9'
const escapeText = (s) => String(s).replace(/[&<>"']/g, (c) => '&#' + c.charCodeAt(0) + ';')
const fixed = (n, d = 2) => Number(n).toFixed(d)
const rate = (n) => fixed(n * 100, 2) + '%'
const show = (n) => fixed(n, 2)
const unit = () => '元'
const diff = (n) => (n > 0 ? '+' : '') + fixed(n) + '%'
const tone = (n) => (n > 1e-8 ? 'rise' : n < -1e-8 ? 'fall' : '')
const change = (a, b) => 100 * (a / b - 1)
const signed = (n) => '<span class="' + tone(n) + '">' + diff(n) + '</span>'
const paths = {
  overview: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  candles: 'M5 4v5m0 9v3M3 9h4v9H3z M12 2v3m0 8v6m-2-14h4v8h-4z M19 6v5m0 6v4m-2-10h4v6h-4z',
  predict: 'M3 18l6-7 4 3 8-10m-6 0h6v6',
  compare: 'M3 4v16h18M7 15V9m6 6V5m6 10v-4',
  db: 'M3 6c0-5 18-5 18 0s-18 5-18 0zm0 0v12c0 5 18 5 18 0V6M3 12c0 5 18 5 18 0',
  arrow: 'M5 12h14m-6-6 6 6-6 6',
  back: 'M15 6l-6 6 6 6',
  next: 'M9 6l6 6-6 6',
  download: 'M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4',
  timer: 'M3 10a9.3 9.3 0 1 1 .6 6M3 4v6h6m3-3v5l4 2',
  close: 'M6 6l12 12M18 6 6 18',
  rows: 'M4 6h16M4 12h16M4 18h16',
  terminal: 'M3 4h18v16H3zM7 9l3 3-3 3m6 0h4',
  down: 'M6 9l6 6 6-6',
  check: 'M4 12l5 5L20 6',
  find: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6',
}
function icon(k) {
  return (
    '<svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7"><path d="' +
    paths[k] +
    '"/></svg>'
  )
}
function btn(action, text, cls = '', disabled = false) {
  return (
    '<button data-act="' +
    action +
    '" class="' +
    cls +
    '" ' +
    (disabled ? 'disabled' : '') +
    '>' +
    text +
    '</button>'
  )
}
function segment(k, options, v) {
  return (
    '<div class="segment">' +
    options.map(([val, label]) => btn(k + ':' + val, label, v === val ? 'selected' : '')).join('') +
    '</div>'
  )
}
const periods = () =>
  segment(
    'n',
    [
      [20, '1月'],
      [60, '3月'],
      [120, '半年'],
      [250, '1年'],
      [500, '2年'],
      [9999, '全部'],
    ],
    state.n,
  )
const horizons = () =>
  segment(
    'h',
    [
      [1, '1 日'],
      [5, '5 日'],
      [10, '10 日'],
    ],
    state.h,
  )
function toast(t) {
  clearTimeout(noticeTimer)
  $('#toast').textContent = t
  $('#toast').classList.add('show')
  noticeTimer = setTimeout(() => $('#toast').classList.remove('show'), 4100)
}
function modal(title, content) {
  panel.innerHTML =
    '<div class="between"><h2>' +
    title +
    '</h2>' +
    btn('close', icon('close'), 'bare') +
    '</div>' +
    content
  if (!panel.open) panel.showModal()
  panel.scrollTop = 0
}
async function api(path, q = {}) {
  const start = performance.now()
  let status = 200,
    result
  try {
    if (SERVER) {
      const res = await fetch('/api/' + path, {
        method: 'POST',
        body: JSON.stringify(q),
        headers: { 'Content-Type': 'application/json', 'X-Session': session },
      })
      status = res.status
      result = await res.json()
      if (status === 401) session = ''
      if (!res.ok) throw Error(result.error)
    } else result = await localEngine(path, q)
    return result
  } catch (e) {
    if (status === 200) status = 400
    result = { error: e.message }
    throw e
  } finally {
    const input = path === 'login' ? {} : q.csv ? { id: q.id, bytes: q.csv.length } : q
    log.unshift({
      path,
      status,
      input,
      ms: fixed(performance.now() - start, 1),
      time: new Date().toLocaleTimeString(),
      output: path === 'login' ? '凭据已隐藏' : JSON.stringify(result, null, 2).slice(0, 4200),
    })
    if (log.length > 60) log.pop()
  }
}
function csvFile(name, lines) {
  const blob = new Blob(['\ufeff' + lines.map((r) => r.join(',')).join('\r\n')], {
    type: 'text/csv;charset=utf-8',
  })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = name + '.csv'
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 2000)
}
function mini(a, color = accent) {
  const hi = Math.max(...a),
    lo = Math.min(...a)
  const points = a
    .map(
      (v, i) =>
        fixed((76 * i) / (a.length - 1), 1) + ',' + fixed(22 - (19 * (v - lo)) / (hi - lo || 1), 1),
    )
    .join(' ')
  return (
    '<svg viewBox="0 0 76 26" class="spark"><polyline points="' +
    points +
    '" fill="none" stroke="' +
    color +
    '" stroke-width="1.5" stroke-linejoin="round"/></svg>'
  )
}
function line(name, data, color = accent, extra = {}) {
  return {
    name,
    data,
    type: 'line',
    symbol: 'none',
    showSymbol: false,
    itemStyle: { color },
    lineStyle: { width: 2, color },
    ...extra,
  }
}
function fill(hex) {
  return {
    color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
      { offset: 0, color: hex + '2c' },
      { offset: 1, color: hex + '01' },
    ]),
  }
}
function plot(id, days, series, opts = {}) {
  const el = document.getElementById(id)
  const chart = echarts.init(el, null, { renderer: 'svg' })
  charts.push(chart)
  const general = {
    color: [accent, alt, '#657ca9'],
    textStyle: { fontFamily: 'Arial, Microsoft YaHei, sans-serif', color: muted },
    animation: false,
    grid: { top: 20, bottom: 12, left: 5, right: 24, containLabel: true },
    tooltip: {
      trigger: 'axis',
      confine: true,
      backgroundColor: '#fff',
      borderColor: rule,
      textStyle: { color: ink, fontSize: 13 },
      axisPointer: { type: 'line', lineStyle: { color: '#829597', type: 'dashed' } },
      valueFormatter: (v) => (typeof v === 'number' ? fixed(v, 2) : v),
    },
    xAxis: {
      type: 'category',
      data: days,
      axisTick: { show: false },
      axisLine: { lineStyle: { color: rule } },
      axisLabel: {
        hideOverlap: true,
        margin: 13,
        color: muted,
        formatter: (v) => (/^\d{4}-/.test(v) ? (days.length > 250 ? v.slice(0, 7) : v.slice(5)) : v),
      },
    },
    yAxis: {
      type: 'value',
      scale: true,
      splitNumber: 5,
      axisLabel: { color: muted },
      splitLine: { lineStyle: { color: rule, type: 'dashed' } },
    },
  }
  chart.setOption({ ...general, ...opts, series })
  return chart
}
function key(color, label, dashed = false) {
  return (
    '<span class="key"><i style="border-color:' +
    color +
    ';border-style:' +
    (dashed ? 'dashed' : 'solid') +
    '"></i>' +
    label +
    '</span>'
  )
}
function tbl(head, body, cls = '') {
  return (
    '<div class="scroll ' +
    cls +
    '"><table><thead><tr>' +
    head.map((k) => '<th>' + k + '</th>').join('') +
    '</tr></thead><tbody>' +
    body +
    '</tbody></table></div>'
  )
}
function row(values, attrs = '') {
  return '<tr ' + attrs + '>' + values.map((t) => '<td>' + t + '</td>').join('') + '</tr>'
}
function stat(k, v, s = '') {
  return (
    '<div class="stat"><label>' + k + '</label><strong>' + v + '</strong><small>' + s + '</small></div>'
  )
}
window.addEventListener('resize', () => charts.forEach((c) => c.resize()))
