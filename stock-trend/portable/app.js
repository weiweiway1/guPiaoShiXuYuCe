state.mode = 'balanced'
let batchData, loaded
const menu = () => ['行情总览', '量价分析', '趋势预测', '模型评估', '数据管理']
function header() {
  const logo =
    '<path d="M4 10v14m0-10v7m9-17v21m9-16v19m9-27v18" stroke-width="2"/><path d="M4 14v6m9-12v11m9-6v10m9-18v9" stroke-width="6"/>'
  return `<header><div class="frame nav"><div class="brand"><svg width="34" height="34" viewBox="0 0 36 36" stroke="currentColor" fill="none">${logo}</svg><b>个股趋势</b></div>
    <nav>${menu()
      .map((name, i) =>
        btn(
          'page:' + i,
          icon(['overview', 'candles', 'predict', 'compare', 'db'][i]) + name,
          i === state.page ? 'active' : '',
        ),
      )
      .join('')}</nav>
    <div class="connection"><span></span>${SERVER ? '本机服务' : '离线单页'}</div>
    ${btn('requests', icon('terminal') + (SERVER ? ' 请求记录' : ' 操作记录'), 'outline apiBtn')}</div></header>`
}
function title(d) {
  if (state.page >= 3)
    return `<div class="title between"><div><h1>${menu()[state.page]}</h1><p>${state.page === 3 ? '多尺度时序网络　/　独立时间段测试' : '本地行情与模型状态'}</p></div>
  ${state.page === 3 ? btn('report', icon('download') + ' 导出评估', 'outline') : btn('refresh', '刷新', 'outline')}</div>`
  const choice = catalog.stocks.find((s) => s.id === state.id)
  const label = choice.name
  return `<div class="title between"><div class="controls">
    <div class="choose"><h1>${label}${icon('down')}</h1>
    <select id="asset" aria-label="选择股票">${catalog.stocks.map((s) => '<option value="' + s.id + '" ' + (s.id === state.id ? 'selected' : '') + '>' + (s.id + '　') + s.name + '</option>').join('')}</select></div>
    <span class="marketlabel">${choice.id + '　' + choice.industry}</span></div>
    <div class="controls">
    ${state.page === 2 ? btn('example', icon('timer') + ' 历史回放', 'bare') : ''}
    <div class="calendar">${btn('prev', icon('back'), 'bare', !d.previous)}<label class="dateValue">${d.date}<input type="date" aria-label="预测或查询起点" id="date" value="${d.date}" min="${d.first}" max="${d.latest}"></label>${btn('next', icon('next'), 'bare', !d.next)}</div>
    ${d.next ? btn('latest', '回到最新', 'outline') : ''}
    ${state.page === 2 ? btn('predict', '重新预测', 'primary') : btn('page:2', '查看预测 ' + icon('arrow'), 'primary')}
    </div></div>`
}
function admin(d) {
  const newest = d.sources
    .map((s) => s.day)
    .sort()
    .at(-1)
  const oldest = d.sources.map((s) => s.start).sort()[0]
  const additions = d.sources.reduce((n, s) => n + s.added, 0)
  return `<div class="columns even"><section><div class="between"><h2>本地行情</h2><b class="available">已就绪</b></div>
    <div class="pair"><span>可用范围</span><b>${d.sources.length + ' 只股票'}</b></div>
    <div class="pair"><span>行情日期</span><b>${oldest} 至 ${newest}</b></div>
    <div class="pair"><span>本机新增</span><b>${additions} 条</b></div>
    <div class="actions">${btn('page:0', '浏览行情', 'primary')}${btn('demo', '进入历史回放', 'outline')}</div>
    <small>已预装行情和模型，直接使用即可。各股可用日期以数据目录为准。</small></section>
    <section><div class="between"><h2>模型服务</h2>${SERVER ? (session ? btn('logout', '退出管理', 'link') : btn('login', '管理登录', 'link')) : ''}</div>
    <div class="pair"><span>${d.model}　多尺度时序网络</span><b>${d.active ? '已启用' : '已暂停'}</b></div>
    <div class="pair"><span>训练设备</span><b>${d.device}</b></div>
    <div class="pair"><span>窗口与步长</span><b>60 日　/　1、5、10 日</b></div>
    <div class="actions">${btn('toggle', d.active ? '暂停预测' : '启用预测', 'outline')}${SERVER ? btn('history', '服务记录', 'outline') : ''}</div>
    <small>启停状态仅在当前运行期间有效，暂停后仍可查询历史行情。</small></section></div>
    <section class="extend"><details id="additional"><summary>可选 · 追加行情 <small>仅更新本地数据时使用</small></summary>
    <p>按所选股票追加同口径的日线，沪深 300 当日对数收益使用小数。请使用模板，日期按 YYYY-MM-DD 递增，每次最多 1,000 行。请勿遗漏交易日。</p>
    <div class="actions">${SERVER && !session ? btn('login', '先登录管理', 'outline') : ''}${btn('template', '下载 CSV 模板', 'link')}</div>
    ${SERVER && !session ? '' : '<div class="actions">' + ('<select aria-label="选择追加股票" id="importCode">' + catalog.stocks.map((s) => '<option value="' + s.id + '" ' + (s.id === state.id ? 'selected' : '') + '>' + s.id + ' ' + s.name + '</option>').join('') + '</select>') + '<label class="upload"><input type="file" id="file" accept=".csv,text/csv"><span id="filename">选择 CSV 表格</span></label>' + btn('import', '追加行情', 'primary') + (additions ? btn('reset', '还原随包数据', 'outline') : '') + '</div>'}
    <small>${SERVER ? '本机新增行情会自动保存。还原只清空本项目全部新增行情，保留随包行情与操作记录。' : '单页版的改动只保留至刷新页面。'}</small></details></section>
    <section><div class="between"><h2>数据目录</h2><small>点选名称查看行情</small></div>${tbl(
      ['名称', '代码', '有效观测数', '最后观测日'],
      d.sources
        .map((s) => row([s.name, s.id, s.n, s.day], 'tabindex="0" data-act="browse:' + s.id + '"'))
        .join(''),
      'directory',
    )}</section>`
}
function params() {
  return { id: state.id, day: state.day, n: state.n }
}
async function render() {
  const keepExpanded = $('#additional')?.open
  const ticket = ++requestNo
  const page = state.page,
    q = params()
  const d = await api(
    ['dashboard', 'analysis', 'dashboard', 'experiments', 'models'][page],
    page < 3 ? q : {},
  )
  if (ticket !== requestNo) return
  let p
  if (page === 2) {
    try {
      p = await api(state.reveal ? 'replay' : 'predict', { id: q.id, day: d.date })
    } catch (e) {
      if (ticket === requestNo) toast(e.message)
    }
  }
  if (ticket !== requestNo) return
  if (page < 3 && state.day && state.day !== d.date) {
    toast('所选日期没有有效行情，已采用 ' + d.date)
    state.day = d.date
  }
  const content = [
    () => overview(d),
    () => analysis(d),
    () =>
      p
        ? forecast(d, p)
        : '<section><h2>预测暂不可用</h2><p>请检查数据管理中的模型状态和启动窗口。</p>' +
          btn('page:4', '数据管理', 'outline') +
          '</section>',
    () => comparison(d),
    () => admin(d),
  ][page]()
  for (const c of charts) c.dispose()
  charts = []
  view = d
  loaded = p
  root.innerHTML =
    header() +
    '<main class="frame">' +
    title(d) +
    content +
    '<footer class="between"><span>' +
    '股票时序趋势预测系统　·　固定股票池' +
    '</span><span>仅供教学与研究　/　不构成投资建议</span></footer></main>'
  if (page === 4 && keepExpanded) $('#additional').open = true
  if (page === 0) drawOverview(d)
  if (page === 1) drawAnalysis(d)
  if (page === 2 && p) drawForecast(d, p)
  if (page === 3) drawComparison(d)
}
function requestPanel() {
  modal(
    SERVER ? '本次访问的接口请求' : '本次访问的操作',
    `<p>最近 60 条，点击查看参数及响应摘要。耗时含页面接收数据的时间。</p>` +
      log
        .map(
          (
            v,
          ) => `<details><summary><time>${v.time}</time> <b class="${v.status === 200 ? 'fall' : 'rise'}">${v.status}</b>　${SERVER ? 'POST /api/' : ''}${v.path}<span>${v.ms} ms</span></summary>
    <pre>${escapeText(JSON.stringify(v.input))}\n\n${escapeText(v.output)}</pre></details>`,
        )
        .join(''),
  )
}
function exportReport() {
  const rows = [
    [
      '步长',
      '分类方式',
      '准确率',
      '宏F1',
      '区间覆盖率',
      '平均宏AUC',
      '网络振幅MAE',
      '线性振幅MAE',
      '近5日振幅MAE',
      '近20日振幅MAE',
    ],
  ]
  for (const m of view.metrics) {
    for (const k of ['net', 'accurate', 'raw', 'linear', 'flat', 'momentum'])
      rows.push([
        m.h,
        k,
        m[k].accuracy,
        m[k].macroF1,
        k === 'net' || k === 'accurate' ? m.coverage : '',
        k === 'net' || k === 'accurate' ? m.macroAuc : '',
        m.netMAE,
        m.linearMAE,
        m.ma5MAE,
        m.ma20MAE,
      ])
  }
  csvFile(document.title + '评估', rows)
}
async function showBatch() {
  batchData = await api('batch', { id: state.id, day: view.date })
  const labels = ['名称', '起点', '趋势', '下界', '中位数', '上界']
  const records = batchData.map((a) => {
    const v = a.values.find((t) => t.h === state.h)
    return [a.name, a.date, directions[forecastLabel(v)], show(v.lo), show(v.mid), show(v.hi)]
  })
  modal(
    state.h + ' 日批量预测',
    '<p>单位为' +
      unit() +
      '。各品种取选定日期或此前最近一次有效行情。</p>' +
      tbl(
        labels,
        records.map((r, i) => row(r, 'tabindex="0" data-act="id:' + batchData[i].id + '"')).join(''),
      ) +
      '<div class="actions">' +
      btn('downloadBatch', '导出批量结果', 'primary') +
      '</div>',
  )
  batchData = [labels, ...records]
}
function login() {
  modal(
    '管理登录',
    '<p>输入本机服务启动窗口中的 6 位管理码。每次重启会生成新码，授权有效期 1 小时。</p><form id="auth"><input required type="password" autocomplete="off" maxlength="6" pattern="[0-9]{6}" inputmode="numeric" placeholder="管理码"><button class="primary">登录</button><p id="loginError"></p></form>',
  )
  $('#auth input').focus()
  $('#auth').onsubmit = async (e) => {
    e.preventDefault()
    try {
      const r = await api('login', { pin: $('#auth input').value })
      session = r.session
      panel.close()
      await render()
      toast('已进入管理模式')
    } catch (err) {
      $('#loginError').textContent = err.message
    }
  }
}
async function dispatch(action) {
  const [k, v] = action.split(':')
  if (k === 'close') return panel.close()
  if (k === 'requests') return requestPanel()
  if (k === 'batch') return showBatch()
  if (k === 'saveResult') {
    const hdr = [
      '名称',
      '起点',
      '步长',
      '下界',
      '中位数',
      '上界',
      '预测类别',
      '目标日',
      '实际值',
      ...[
        '判断方式',
        '实际类别',
        '下跌概率',
        '震荡概率',
        '上涨概率',
        '预测日均对数振幅(%)',
        '实际日均对数振幅(%)',
      ],
    ]
    const data = loaded.values.map((x, i) => {
      const a = loaded.actual?.[i]
      return [
        loaded.name,
        loaded.date,
        x.h,
        show(x.lo),
        show(x.mid),
        show(x.hi),
        directions[forecastLabel(x)],
        a?.day || '',
        a ? show(a.value) : '',
        ...[
          state.mode === 'balanced' ? '均衡识别' : '命中率优先',
          a ? directions[a.label] : '',
          ...x.pr.map(rate),
          fixed(x.range),
          a ? fixed(a.realizedRange) : '',
        ],
      ]
    })
    return csvFile(loaded.name + '预测-' + loaded.date, [hdr, ...data])
  }
  if (k === 'report') return exportReport()
  if (k === 'downloadBatch') return csvFile(state.h + '日批量预测', batchData)
  if (k === 'export') {
    const r = await api('export', params())
    return csvFile(view.item.name + '至' + view.date, [r.header.split(','), ...r.rows])
  }
  if (k === 'login') return login()
  if (k === 'logout') {
    await api('logout')
    session = ''
  }
  if (k === 'history') {
    const history = await api('history')
    return modal(
      '服务记录',
      tbl(
        ['本机时间', '接口', '品种', '状态码', '耗时 / ms'],
        history
          .map((r) => row([r.stamp, escapeText(r.route), escapeText(r.code) || '—', r.status, r.ms]))
          .join(''),
      ),
    )
  }
  if (k === 'template') return csvFile('行情导入模板', [catalog.template.split(',')])
  if (['toggle', 'reset', 'import'].includes(k) && SERVER && !session) return login()
  if (k === 'toggle') await api('admin/model', { active: !view.active })
  if (k === 'reset') {
    if (!confirm('清空本项目全部追加的行情？随包数据和原有记录不受影响。')) return
    await api('admin/reset')
    state.day = ''
    toast('已还原随包行情')
  }
  if (k === 'import') {
    const f = $('#file').files[0]
    if (!f || !f.name.toLowerCase().endsWith('.csv') || f.size > 300000)
      throw Error('请选择不超过 300 KB 的 CSV 文件')
    const id = $('#importCode').value
    const r = await api('admin/import', { id, csv: await f.text() })
    state.id = id
    state.day = ''
    toast('已追加 ' + r.added + ' 条记录')
  }
  if (k === 'sort') state.sort = state.sort === 'desc' ? 'asc' : 'desc'
  if (k === 'mode') state.mode = v

  if (k === 'page' || k === 'browse') {
    state.page = k === 'browse' ? 0 : +v
    window.scrollTo(0, 0)
  }
  if (k === 'id' || k === 'browse') {
    state.id = v
    if (state.day && state.day < catalog.stocks.find((s) => s.id === v).first) {
      toast('该品种窗口不足，已回到最新日期')
      state.day = ''
    }
    panel.close()
    if (k === 'browse') state.day = ''
  }
  if (k === 'n' || k === 'h') state[k] = +v
  if (k === 'demo') {
    state.id = '600519'
    state.mode = 'balanced'
    state.h = 5
    state.day = ''
    state.page = 2
    const d = await api('dashboard', params())
    state.day = d.example
    window.scrollTo(0, 0)
  }
  if (k === 'example') {
    state.day = view.example
    state.page = 2
    window.scrollTo(0, 0)
  }
  if (k === 'prev' || k === 'next') state.day = k === 'prev' ? view.previous : view.next
  if (k === 'latest') state.day = ''
  if (k === 'day') state.day = v
  if (!['h', 'mode'].includes(k)) state.reveal = k === 'reveal'
  await render()
  if (k === 'predict' && loaded) toast('已按当前窗口重新计算')
}
function act(s) {
  dispatch(s).catch((e) => toast(e.message))
}
document.addEventListener('click', (e) => {
  const el = e.target.closest('[data-act]')
  if (el && !el.disabled) act(el.dataset.act)
})
document.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && e.target.matches('tr[data-act]')) act(e.target.dataset.act)
})
document.addEventListener('input', (e) => {
  if (e.target.id === 'filter')
    document
      .querySelectorAll('[data-key]')
      .forEach((el) => (el.hidden = !el.dataset.key.includes(e.target.value.trim())))
})
document.addEventListener('change', (e) => {
  if (e.target.id === 'file') $('#filename').textContent = e.target.files[0]?.name || '选择 CSV 表格'

  if (e.target.id === 'asset') act('id:' + e.target.value)
  if (e.target.id === 'date' && e.target.value) {
    if (e.target.value < view.first || e.target.value > view.latest) {
      e.target.value = view.date
      return toast('请选择 ' + view.first + ' 至 ' + view.latest + ' 的日期')
    }
    act('day:' + e.target.value)
  }
})
async function boot() {
  catalog = await api('catalog')
  document.body.className = 'stock'
  accent = '#275493'
  state.id = '600519'
  await render()
}
boot().catch((e) => {
  root.textContent = '加载失败，请检查启动窗口。' + e.message
  console.error(e)
})
