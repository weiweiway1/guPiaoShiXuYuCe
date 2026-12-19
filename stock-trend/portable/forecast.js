const forecastLabel = (p) => (state.mode === 'accurate' ? p.accurate : p.label)
const modeSwitch = () =>
  segment(
    'mode',
    [
      ['balanced', '均衡识别'],
      ['accurate', '命中率优先'],
    ],
    state.mode,
  )
function forecast(d, p) {
  const i = p.values.findIndex((v) => v.h === state.h)
  const v = p.values[i],
    realized = p.actual?.[i]
  const cl = forecastLabel(v)
  const cat =
    p.date < '2021'
      ? '训练期 · 仅演示'
      : p.date < '2023'
        ? '验证期 · 仅演示'
        : p.date === d.latest
          ? '最新观测'
          : d.testing
            ? '样本外回放'
            : '窗口回放'
  const info = `<div class="between"><h2>三类概率</h2>${modeSwitch()}</div>
    <div class="probs">${[2, 1, 0].map((j) => `<div><b>${directions[j]}</b><span class="track"><i style="width:${v.pr[j] * 100}%;background:${colors[j]}"></i></span><b>${rate(v.pr[j])}</b></div>`).join('')}</div>
    <p>柱长为原始概率。分类按验证集选定的类别权重判断，${state.mode === 'accurate' ? '验证期以准确率选权重，倾向于震荡。' : '兼顾三类召回，可能与最大概率不同。'}</p>
    <div class="pair"><span>震荡边界</span><b>${show(p.base * Math.exp(-v.threshold))} – ${show(p.base * Math.exp(v.threshold))} 元</b></div>
    <div class="pair"><span>预计日均对数振幅</span><b>${fixed(v.range)}%</b></div>
    ${realized ? '<div class="pair"><span>实际日均对数振幅</span><b>' + fixed(realized.realizedRange) + '%</b></div>' : ''}`
  let detail = btn('reveal', icon('check') + ' 核对实际走势', 'primary', !d.next)
  if (p.actual) {
    if (!realized) detail = '<p>后续有效观测不足 ' + v.h + ' 日，暂无对应结果。</p>'
    else {
      const hit = realized.value >= v.lo && realized.value <= v.hi
      detail = `<div class="result"><b>${realized.day}　${show(realized.value)}${unit()}</b>　${signed(change(realized.value, p.base))}<br>
        ${'实际' + directions[realized.label] + ' · ' + (realized.label === cl ? '分类命中' : '分类未命中')}　/　${hit ? '落在区间内' : '超出区间'}</div>`
    }
  }
  return `<section class="strip prediction">${stat('未来 ' + v.h + ' 日' + '趋势', '<span style="color:' + colors[cl] + '">' + directions[cl] + '</span>', cat)}
   ${stat('收盘价中位数', show(v.mid) + '<em>元</em>', '当日收盘 ' + show(p.base) + ' 元')}
   ${stat('90% 预测区间', show(v.lo) + ' – ' + show(v.hi) + '<em>' + unit() + '</em>', '第 5 至第 95 百分位')}
   <div class="stat"><label>预测步长</label>${horizons()}<small>按有效观测日计算</small></div></section>
   <div class="columns forecast"><section><div class="between"><h2>历史与预测</h2><small>${d.date} 收盘后</small></div>
   <div class="legend">${key(accent, '收盘价 / 元')}${key(alt, '模型中位数', true)}${key('#94aaa9', '90% 区间')}${p.actual ? key('#74529b', '实际值') : ''}</div>
   <div id="projection" class="chart"></div><div class="foot between"><div><b>历史核对</b><p>${d.next ? '预测仅使用当日及之前的行情。' : '当前是最新观测，可切换至历史日期。'}</p></div>${detail}</div></section>
   <section class="distribution">${info}</section></div>
   <section><div class="between"><h2>各步长预测（${unit()}）</h2><div class="controls">${btn('saveResult', icon('download') + ' 导出预测', 'bare')}${btn('batch', icon('rows') + ' 批量预测', 'outline')}</div></div>
   ${tbl(
     ['步长', '类别', '下界', '中位数', '上界', '实际值', '目标日'],
     p.values
       .map((r, j) =>
         row(
           [
             r.h + ' 日',
             directions[forecastLabel(r)],
             show(r.lo),
             show(r.mid),
             show(r.hi),
             p.actual?.[j] ? show(p.actual[j].value) : '—',
             p.actual?.[j]?.day || '—',
           ],
           'class="' + (r.h === v.h ? 'current' : '') + '" tabindex="0" data-act="h:' + r.h + '"',
         ),
       )
       .join(''),
   )}</section>`
}
function drawForecast(d, p) {
  const c = 4
  const history = d.history.slice(-30)
  const days = history.map((r) => r[0])
  const N = days.length
  const observed = history.map((r) => r[c])
  const fan = [p.base, p.base, p.base].map((v) =>
    Array(N - 1)
      .fill(null)
      .concat(v),
  )
  const actual = Array(N - 1)
    .fill(null)
    .concat(p.base)
  for (let h = 1; h <= state.h; h++) {
    days.push('+' + h + '日')
    const i = p.values.findIndex((v) => v.h >= h),
      r = p.values[i],
      a = p.values[i - 1] || { lo: p.base, mid: p.base, hi: p.base, h: 0 }
    for (const [j, k] of ['lo', 'mid', 'hi'].entries())
      fan[j].push(a[k] + ((r[k] - a[k]) * (h - a.h)) / (r.h - a.h))
    actual.push(p.future?.[h - 1] ?? null)
  }
  const xMax = N + state.h - 1
  const custom = {
    type: 'custom',
    silent: true,
    data: [[N - 1, p.base]],
    tooltip: { show: false },
    renderItem: (params, api) => {
      const points = []
      for (const j of [0, 2]) {
        const edge = []
        for (let i = N - 1; i < days.length; i++) edge.push(api.coord([i, fan[j][i]]))
        points.push(...(j ? edge.reverse() : edge))
      }
      return { type: 'polygon', shape: { points }, style: { fill: '#acc9c977' } }
    },
  }
  const probe = (arr) => arr.map((v, i) => (i < N - 1 || [0, 1, 5, 10].includes(i - N + 1) ? v : null))
  const items = [
    custom,
    line('历史', observed),
    ...['下界', '中位数', '上界'].map((tag, j) =>
      line(tag, probe(fan[j]), j === 1 ? alt : '#94aaa9', {
        symbol: j === 1 ? 'circle' : 'none',
        showSymbol: j === 1,
        connectNulls: true,
        symbolSize: (v, p) => (p.dataIndex === xMax ? 10 : 5),
        lineStyle: { width: j === 1 ? 2 : 1, type: 'dashed' },
      }),
    ),
  ]
  if (p.actual)
    items.push(
      line('实际', actual, '#74529b', {
        symbol: 'diamond',
        showSymbol: true,
        symbolSize: (v, e) => (e.dataIndex === xMax ? 10 : 4),
        connectNulls: true,
      }),
    )
  plot('projection', days, items, {
    xAxis: {
      type: 'category',
      data: days,
      axisLabel: {
        hideOverlap: true,
        interval: (i) => (i < N - 1 ? i % 7 === 0 : i === xMax || [0, 5, 10].includes(i - N + 1)),
        formatter: (v) => (v.startsWith('+') ? v : v.slice(5)),
      },
      axisTick: { show: false },
    },
  })
}
function comparison(m) {
  const r = m.metrics.find((v) => v.h === state.h)
  let body
  {
    const sets = [
      ['均衡识别', r.net],
      ['命中率优先', r.accurate],
      ['最大概率', r.raw],
      ['线性分类', r.linear],
      ['5 日动量', r.momentum],
      ['始终震荡', r.flat],
    ]
    const cur = state.mode === 'accurate' ? r.accurate : r.net
    body = `<div class="columns even"><section><h2>三分类表现</h2>${tbl(['规则', '准确率', '宏 F1'], sets.map(([k, s]) => row([k, rate(s.accuracy), fixed(s.macroF1, 4)], s === cur ? 'class="current"' : '')).join(''))}
     <p>逐股平均宏 AUC 为 ${fixed(r.macroAuc, 4)}。类别占比不均，准确率较高的规则也可能漏掉多数涨跌。</p></section>
     <section><div class="between"><h2>混淆矩阵</h2>${modeSwitch()}</div><div id="matrix"></div>
     <small>行是实际类别，列是预测类别。底色深浅表示行内占比。</small></section></div>
     <section><h2>未来日均对数振幅 · 平均绝对误差</h2>
     <div class="bars">${[
       ['多尺度网络', r.netMAE],
       ['线性模型', r.linearMAE],
       ['过去 5 日均值', r.ma5MAE],
       ['过去 20 日均值', r.ma20MAE],
     ]
       .map(([n, x], i) => bar(n, x, Math.max(r.ma5MAE, r.ma20MAE, r.linearMAE, r.netMAE), i === 0))
       .join('')}</div><small>单位为百分点。数值越低，预计的振幅越接近实际值。</small></section>`
  }
  return `<section class="strip">${stat('测试起点', m.counts[2].toLocaleString(), '2023 年起 · 统一窗口')}
    ${stat('宏平均 F1', fixed((state.mode === 'accurate' ? r.accurate : r.net).macroF1, 4), '三类等权平均')}
    ${stat('区间覆盖率', rate(r.coverage), '名义覆盖率 90%')}<div class="stat"><label>测试步长</label>${horizons()}<small>同批样本横向比较</small></div></section>
    ${body}<p>固定测试快照，按品种与日期计数。训练截至 2020 年，2021—2022 年用于验证。每段按最远目标日剔除越界样本，新增行情不改写测试结果。</p>`
}
function bar(k, v, hi, on) {
  return (
    '<div><b>' +
    k +
    '</b><span class="track"><i style="width:' +
    (v / hi) * 100 +
    '%;background:' +
    (on ? accent : '#afbbc0') +
    '"></i></span><b>' +
    fixed(v, 4) +
    '</b></div>'
  )
}
function drawComparison(m) {
  const chart = echarts.init($('#matrix'), null, { renderer: 'svg' })
  charts.push(chart)
  {
    const cm = m.metrics.find((v) => v.h === state.h)[state.mode === 'accurate' ? 'accurate' : 'net'].cm
    chart.setOption({
      animation: false,
      grid: { top: 16, bottom: 30, left: 50, right: 10 },
      xAxis: { type: 'category', data: directions },
      yAxis: { type: 'category', data: directions, inverse: true },
      visualMap: { min: 0, max: 1, show: false, inRange: { color: ['#f5f8fc', '#6b9aca', '#163f71'] } },
      series: [
        {
          type: 'heatmap',
          data: cm.flatMap((a, i) => a.map((v, j) => [j, i, v / a.reduce((x, y) => x + y)])),
          itemStyle: { borderColor: 'white', borderWidth: 2 },
          label: {
            show: true,
            fontSize: 15,
            formatter: (p) => cm[p.value[1]][p.value[0]].toLocaleString(),
          },
        },
      ],
    })
  }
}
