'use strict'
// Dates are always ISO strings. Never use a future row to fill a missing date.
function createMarket(data, metrics, infer, save = () => {}) {
  const assets = data.assets
  const ids = Object.keys(assets).sort((a, b) => Number(a) - Number(b)),
    closeColumn = 4
  const stocks = ids.map((id) => ({
    id,
    first: assets[id].rows[60][0],
    name: assets[id].name,
    industry: assets[id].industry,
  }))
  const origins = new Map(ids.map((id) => [id, assets[id].rows.length]))
  let active = true
  const change = (a, b) => (a / b - 1) * 100
  const select = (id, day) => {
    if (!ids.includes(id)) throw Error('请选择列表中的品种')
    const rows = assets[id].rows
    const t = day ? rows.findLastIndex((r) => r[0] <= day) : rows.length - 1
    if (t < 60) throw Error('这个日期之前的有效行情不足 61 条，请换一个日期')
    return { rows, t, c: closeColumn }
  }
  const template = '日期,开盘,最高,最低,收盘,成交量,沪深300日对数收益'
  function append(id, csv) {
    const { rows } = select(id)
    const [header, ...lines] = csv.trim().split(/\r?\n/)
    if (header !== template || !lines.length || lines.length > 1000)
      throw Error('请使用下载的表头，每次导入 1 至 1000 行')
    let prev = rows.at(-1)[0]
    const more = lines.map((line, i) => {
      const [day, ...s] = line.trim().split(',')
      const a = s.map(Number)
      const date = new Date(day + 'T00:00:00Z')
      const [o, h, l, c, v, m] = a
      const bad =
        a.length !== 6 ||
        l <= 0 ||
        h > 1e7 ||
        l > Math.min(o, c) ||
        h < Math.max(o, c) ||
        !Number.isSafeInteger(v) ||
        v <= 0 ||
        Math.abs(m) > 1
      if (
        !/^\d{4}-\d\d-\d\d$/.test(day) ||
        !(date > 0) ||
        date.toISOString().slice(0, 10) !== day ||
        day <= prev ||
        bad ||
        s.some((v) => !v.trim()) ||
        !a.every(Number.isFinite)
      )
        throw Error('第 ' + (i + 2) + ' 行异常，请检查时间顺序、列数和数值')
      prev = day
      return [day, ...a]
    })
    save(id, more)
    rows.push(...more)
    return { added: more.length, day: prev }
  }
  function input(id, day) {
    const { rows, t } = select(id, day)
    return { id, rows: rows.slice(t - 60, t + 1) }
  }
  return async function route(path, q = {}) {
    const { id, day } = q
    if (day) {
      const parsed = new Date(day + 'T00:00:00Z')
      if (
        typeof day !== 'string' ||
        !/^\d{4}-\d{2}-\d{2}$/.test(day) ||
        !Number.isFinite(parsed.getTime()) ||
        parsed.toISOString().slice(0, 10) !== day
      )
        throw Error('请使用有效日期 YYYY-MM-DD')
    }
    if (path === 'catalog') return { product: 'stock-trend', stocks, template, counts: metrics.counts }
    if (path === 'experiments') return metrics
    if (path === 'models')
      return {
        active,
        model: 'ST-60',
        device: metrics.device,
        sources: stocks.map((s) => ({
          ...s,
          start: assets[s.id].rows[0][0],
          added: assets[s.id].rows.length - origins.get(s.id),
          n: assets[s.id].rows.length,
          day: assets[s.id].rows.at(-1)[0],
        })),
      }
    if (path === 'admin/model') {
      if (typeof q.active !== 'boolean') throw Error('请指定启用状态')
      active = q.active
      return { active }
    }
    if (path === 'admin/import') {
      if (typeof q.csv !== 'string' || q.csv.length > 300000) throw Error('请传入有效的 CSV 表格')
      return append(id, q.csv)
    }
    if (path === 'admin/reset') {
      save(null, null)
      for (const code of ids) assets[code].rows.length = origins.get(code)
      return { reset: true }
    }
    const { rows, t, c } = select(id, day)
    const date = rows[t][0],
      n = [20, 60, 120, 250, 500, 9999].includes(q.n) ? q.n : 120
    if (path === 'export') return { header: template, rows: rows.slice(0, t + 1) }
    if (path === 'dashboard' || path === 'analysis') {
      const list = ids
        .map((code) => {
          const r = assets[code].rows,
            k = r.findLastIndex((v) => v[0] <= date),
            i = closeColumn
          if (k < 20) return null
          return {
            id: code,
            name: assets[code].name,
            value: r[k][i],
            date: r[k][0],
            daily: change(r[k][i], r[k - 1][i]),
            weekly: change(r[k][i], r[k - 5][i]),
            monthly: change(r[k][i], r[k - 20][i]),
            series: r.slice(k - 19, k + 1).map((a) => a[i]),
          }
        })
        .filter(Boolean)
      const start = Math.max(0, t - n + 1)
      const history = rows.slice(start, t + 1)
      const result = {
        date,
        testing: date >= '2023' && t + 10 < origins.get(id),
        first: rows[60][0],
        latest: rows.at(-1)[0],
        previous: t > 60 ? rows[t - 1][0] : null,
        next: rows[t + 1]?.[0],
        example: rows[origins.get(id) - 26][0],
        history,
        list,
        item: list.find((v) => v.id === id),
        n: t + 1,
      }
      if (path === 'analysis') {
        result.ma = [5, 20, 60].map((w) =>
          history.map((_, j) => {
            const ix = start + j
            return ix < w - 1 ? null : rows.slice(ix - w + 1, ix + 1).reduce((s, r) => s + r[4], 0) / w
          }),
        )
      }
      return result
    }
    if (path === 'predict' || path === 'batch' || path === 'replay') {
      if (!active) throw Error('模型已暂停，请在数据管理中启用')
      const eligible = path === 'batch' ? ids.filter((code) => assets[code].rows[60][0] <= date) : [id]
      const queries = eligible.map((code) => input(code, date))
      const results = await infer(queries)
      const batch = queries.map(({ id, rows }, i) => ({
        id,
        name: assets[id].name,
        date: rows.at(-1)[0],
        base: rows.at(-1)[closeColumn],
        values: results[i],
      }))
      if (path === 'batch') return batch
      if (path === 'replay') {
        const actual = batch[0].values.map(({ h, threshold }) => {
          const r = rows[t + h]
          if (!r) return null
          const ret = Math.log(r[c] / rows[t][c])
          const realizedRange =
            (100 *
              rows.slice(t + 1, t + h + 1).reduce((sum, row) => sum + Math.log(row[2] / row[3]), 0)) /
            h
          return {
            day: r[0],
            value: r[c],
            label: ret > threshold ? 2 : ret < -threshold ? 0 : 1,
            realizedRange,
          }
        })
        return { ...batch[0], actual, future: rows.slice(t + 1, t + 11).map((r) => r[c]) }
      }
      return batch[0]
    }
    throw Error('未知接口')
  }
}
