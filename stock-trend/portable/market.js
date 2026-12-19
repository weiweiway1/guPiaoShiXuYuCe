function overview(d) {
  const { item, history: hist } = d
  const vs = hist.map((r) => r[4])
  const base = hist.at(-1)
  const fourth = stat('当日成交量', fixed(base[5] / 1e4, 0) + '<em>万股</em>', '成交量按股统计')
  const cells =
    stat('收盘价', show(item.value) + '<em>' + unit() + '</em>', signed(item.daily) + '　较上日') +
    stat('近 5 日变动', signed(item.weekly), '截至 ' + d.date) +
    stat('近 20 日变动', signed(item.monthly), '按有效观测日计算') +
    fourth
  return `<section class="strip">${cells}</section>
    <div class="columns"><div class="stack"><section>
    <div class="between"><h2>收盘价走势</h2>${periods()}</div>
    <div class="between legend">${key(accent, item.name + '（' + unit() + '）')}<span>${hist[0][0]}　—　${d.date}</span></div>
    <div id="mainplot" class="chart"></div>
    <div class="foot between"><div>区间高点　<b>${show(Math.max(...vs))}</b>　　 低点　<b>${show(Math.min(...vs))}</b></div>
    ${btn('page:1', '查看量价' + icon('arrow'), 'link')}</div></section>
    <section class="cta between"><div><h2>历史回放</h2><p>选择起点，先看模型结果，再核对后续走势。</p></div>${btn('example', icon('timer') + ' 进入回放', 'primary')}</section></div>
    <section class="listing"><div class="between"><h2>股票池</h2>
    <small>31 只个股 · 点选切换</small></div>
    <input class="filter" id="filter" placeholder="查找股票名称或代码" aria-label="查找股票名称或代码">
    ${tbl(
      [
        '股票',
        '收盘 / 元',
        btn(
          'sort',
          '日变动 ' + (state.sort === 'desc' ? '↓' : state.sort === 'asc' ? '↑' : '↕'),
          'bare',
        ),
        '近 20 日',
      ],
      [...d.list]
        .sort((a, b) =>
          state.sort === 'id'
            ? a.id.localeCompare(b.id, undefined, { numeric: true })
            : (a.daily - b.daily) * (state.sort === 'desc' ? -1 : 1),
        )
        .map((r) =>
          row(
            [
              '<b>' + r.name + '</b>' + ('<small>' + r.id + '</small>'),
              show(r.value),
              signed(r.daily),
              mini(r.series, r.monthly > 0 ? colors[2] : r.monthly < 0 ? colors[0] : muted),
            ],
            'class="' +
              (r.id === state.id ? 'current' : '') +
              '" tabindex="0" title="行情日 ' +
              r.date +
              '" data-act="id:' +
              r.id +
              '" data-key="' +
              r.name +
              r.id +
              '"',
          ),
        )
        .join(''),
      'list',
    )}
    <div class="foot">停牌时取最近有效收盘价。</div></section></div>`
}
function drawOverview(d) {
  const c = 4
  const graph = plot(
    'mainplot',
    d.history.map((r) => r[0]),
    [
      line(
        d.item.name,
        d.history.map((r) => r[c]),
        accent,
        { areaStyle: fill(accent), sampling: 'lttb' },
      ),
    ],
  )
  graph.on('click', (e) => {
    if (e.name >= d.first) dispatch('day:' + e.name)
  })
}
function analysis(d) {
  const series = d.history
  const title = '日线与移动平均线'
  const keys = [key(alt, 'MA5'), key(accent, 'MA20'), key('#82649f', 'MA60')]
  const extra = '<small>红涨绿跌 · 单位为元</small>'
  const title2 = '成交量 / 万股'
  const detail = tbl(
    ['交易日', '开盘', '最高', '最低', '收盘', '成交量 / 万股'],
    series
      .slice(-10)
      .reverse()
      .map((r) => row([r[0], ...r.slice(1, 5).map(show), fixed(r[5] / 10000)]))
      .join(''),
  )
  return `<section class="analysis"><div class="between"><h2>${title}</h2>${periods()}</div>
    <div class="between legend"><div>${keys.join('')}</div>${extra}</div>
    <div id="detailplot" class="chart"></div>
    <div class="legend between"><span>${title2}　·　${series[0][0]} 至 ${d.date}</span></div><div id="volume"></div>
    </section><section><div class="between"><h2>近 10 日明细</h2>${btn('export', icon('download') + ' 导出历史数据', 'link')}</div>${detail}</section>`
}
function drawAnalysis(d) {
  const history = d.history,
    days = history.map((r) => r[0])
  {
    const price = plot('detailplot', days, [
      {
        name: '开收低高',
        type: 'candlestick',
        data: history.map((r) => [r[1], r[4], r[3], r[2]]),
        itemStyle: {
          color: colors[2],
          color0: colors[0],
          borderColor: colors[2],
          borderColor0: colors[0],
        },
      },
      ...d.ma.map((a, k) =>
        line('MA' + [5, 20, 60][k], a, [alt, accent, '#82649f'][k], { lineStyle: { width: 1.6 } }),
      ),
    ])
    const vol = plot(
      'volume',
      days,
      [
        {
          name: '万股',
          type: 'bar',
          data: history.map((r) => ({
            value: r[5] / 1e4,
            itemStyle: { color: r[4] >= r[1] ? colors[2] : colors[0], opacity: 0.75 },
          })),
        },
      ],
      { yAxis: { type: 'value', splitNumber: 2, splitLine: { show: false } } },
    )
    echarts.connect([price, vol])
  }
}
