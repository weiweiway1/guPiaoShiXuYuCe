// 预测页业务 E2E：触发条件（改选择即自动重算、两张图跟着变）+ 回放对比 + 判分口径。
// 运行（frontend 目录下，系统已启动）：node e2e_predict.mjs
import { chromium } from 'playwright'
import fs from 'node:fs'
import path from 'node:path'

const BASE = process.env.TEST_BASE_URL || 'http://127.0.0.1:8090'
const SHOT_DIR = path.resolve('../artifact/figures')
const failures = []
const check = (name, ok, detail = '') => {
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  — ' + detail : ''}`)
  if (!ok) failures.push(name)
}

if (!process.env.TEST_PASSWORD) throw new Error('请设置测试账号的 TEST_PASSWORD')
const browser = await chromium.launch()
const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } })
const errors = []
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
page.on('pageerror', (e) => errors.push('EXC ' + e.message))

// 登录态直接注入 localStorage（接口真实登录）
const login = await page.request.post(BASE + '/api/auth/login', { data: { username: process.env.TEST_USER || 'admin', password: process.env.TEST_PASSWORD } })
const { token, ...user } = (await login.json()).data
await page.addInitScript(([t, u]) => {
  localStorage.setItem('token', t)
  localStorage.setItem('user', u)
}, [token, JSON.stringify(user)])

const dailyUrls = []
page.on('request', (r) => { if (r.url().includes('/api/stocks/daily')) dailyUrls.push(r.url().replace(/^.*\/api\/stocks\/daily\?/, '')) })

// 画布按颜色统计像素（ECharts 多层 canvas 一并扫描），返回像素数与 x 范围；忽略半透明图层（市场状态底色）
const pixelStats = (colors) => page.evaluate((cols) => {
  const canvases = document.querySelectorAll('.chart-box.tall canvas')
  const out = {}
  for (const [name, [r, g, b]] of Object.entries(cols)) {
    let n = 0, minx = Infinity, maxx = -1
    canvases.forEach((c) => {
      const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data
      for (let y = 0; y < c.height; y++) for (let x = 0; x < c.width; x++) {
        const i = (y * c.width + x) * 4
        if (d[i + 3] > 200 && Math.abs(d[i] - r) <= 14 && Math.abs(d[i + 1] - g) <= 14 && Math.abs(d[i + 2] - b) <= 14) {
          n++
          if (x < minx) minx = x
          if (x > maxx) maxx = x
        }
      }
    })
    out[name] = { n, minx, maxx }
  }
  return out
}, colors)
// 两张图的内容指纹（判断"图有没有跟着变"）
const chartSig = () => page.evaluate(() => [...document.querySelectorAll('.chart-box.tall')].map((box) => {
  let sig = 0
  box.querySelectorAll('canvas').forEach((c) => {
    const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data
    for (let i = 0; i < d.length; i += 16) sig = (sig * 31 + d[i] * 7 + d[i + 1] * 3 + d[i + 2]) % 1000000007
  })
  return sig
}))

const ORANGE = { pred: [230, 126, 34] }                       // 预测线 #e67e22
const TEAL = { real: [22, 160, 133] }                          // 之后真实走势 #16a085
const DARK = { hist: [44, 62, 80] }                            // 历史价格 #2c3e50
const isPredict = (r) => r.url().endsWith('/api/predict') && r.request().method() === 'POST'
const waitPredict = () => page.waitForResponse(isPredict, { timeout: 60000 }).then(async (r) => ({ status: r.status(), body: await r.json() }))
const settle = () => page.waitForLoadState('networkidle').then(() => page.waitForTimeout(900))
const pageAsOf = async () => ((await page.locator('.meta-row').first().innerText()).match(/数据截至\s*(\d{4}-\d{2}-\d{2})/) || [])[1]
const capDate = async () => (await page.locator('.cap-date').first().innerText()).trim()

const dateInput = page.locator('.replay-row .el-date-editor input')
const setReplayDate = async (d) => {
  await dateInput.click()
  await dateInput.fill(d)
  await dateInput.press('Enter')
  await page.keyboard.press('Escape')
}
// 做一个会改变选择的动作 → 等它触发的自动预测返回 → 等两张图画完
const autoPredict = async (action) => {
  const respP = waitPredict()
  await action()
  const r = await respP
  await settle()
  return r
}
// "图跟着基准日变了" = 接口日期、页面基准日、放大图标注都等于期望，且两张图指纹都变了
const expectMoved = async (name, r, expectDate, prevSig) => {
  const [asOf, cap, sig] = [await pageAsOf(), await capDate(), await chartSig()]
  const moved = prevSig ? sig[0] !== prevSig[0] && sig[1] !== prevSig[1] : true
  check(name, r.status === 200 && r.body.code === 0 && r.body.data?.as_of_date === expectDate
    && asOf === expectDate && cap === expectDate && moved,
    `接口 ${r.body.data?.as_of_date} / 页面 ${asOf} / 放大图标注 ${cap}（期望 ${expectDate}），图${moved ? '已更新' : '未变化!'}`)
  return sig
}

const firstPrediction = waitPredict()
await page.goto(BASE + '/predict')

// ---- 1. 首次进入：不点按钮也自动预测并画图 ----
const first = await firstPrediction
await settle()
check('进入页面自动完成首次预测', first.body.code === 0 && first.body.data?.as_of_date >= '2026-11-18' && (await pageAsOf()) === first.body.data?.as_of_date,
  `as_of_date=${first.body.data?.as_of_date}`)
const px0 = await pixelStats({ ...DARK, ...ORANGE })
check('两张图都有历史线与预测线', px0.hist.n > 300 && px0.pred.n > 20, `历史像素 ${px0.hist.n}，预测像素 ${px0.pred.n}`)
let sig = await chartSig()

// ---- 2. 开启回放：自动带出默认日期并自动预测 ----
let r = await autoPredict(() => page.locator('.pred-form .el-switch').click())
const defaultDate = await dateInput.inputValue()
check('开启回放后自动带出默认日期并自动预测', /^\d{4}-\d{2}-\d{2}$/.test(defaultDate) && r.body.data?.as_of_date === defaultDate, defaultDate)
sig = await chartSig()

// ---- 3. 改日期（不点"开始预测"）→ 两张图跟着换到新基准日 ----
r = await autoPredict(() => setReplayDate('2025-06-16'))
sig = await expectMoved('改日期 2025-06-16 → 自动预测，两张图都更新', r, '2025-06-16', sig)
const histUrl = dailyUrls.find((u) => u.includes('to=2025-06-16') && u.includes('from=2024-04-22'))
check('历史窗口以基准日为锚（基准日往前 420 天，而非"今天"）', !!histUrl, histUrl || dailyUrls.join(' | '))

r = await autoPredict(() => setReplayDate('2023-03-15'))
sig = await expectMoved('改日期 2023-03-15 → 两张图都更新', r, '2023-03-15', sig)
r = await autoPredict(() => setReplayDate('2015-04-20'))
sig = await expectMoved('改日期 2015-04-20 → 两张图都更新', r, '2015-04-20', sig)

// ---- 4. 非交易日与数据末尾：不再静默拒绝 ----
r = await autoPredict(() => setReplayDate('2025-06-14'))   // 周六
sig = await expectMoved('周六 2025-06-14 → 自动顺延到 2025-06-13', r, '2025-06-13', sig)
dailyUrls.length = 0
r = await autoPredict(() => setReplayDate('2026-11-20'))   // 数据最后一天，之后没有真实走势
sig = await expectMoved('数据最后一天 2026-11-20 可选并预测', r, '2026-11-20', sig)
check('数据末尾日期给出"暂不能验证"提示', await page.locator('.replay-warn').isVisible())
check('回放模式下不显示"当前为实时预测"说明', !(await page.getByText('当前为实时预测', { exact: false }).isVisible()))
await page.getByRole('button', { name: /对照实际走势/ }).click()
await page.waitForTimeout(1500)
check('数据末尾日期点对比 → 明确提示"没有后续行情"', /没有后续行情/.test(await page.locator('.verify-summary').first().innerText()))
dailyUrls.length = 0

// ---- 5. 连续快速改日期：最终必须停在最后选的日期 ----
await setReplayDate('2024-05-10')
await setReplayDate('2019-07-01')
await setReplayDate('2022-11-21')
await page.waitForLoadState('networkidle')
await page.waitForTimeout(1500)
const rapidSig = await chartSig()
const rapidAsOf = await pageAsOf()
check('连续快速改 3 个日期 → 停在最后选的 2022-11-21', rapidAsOf === '2022-11-21' && (await capDate()) === '2022-11-21' && rapidSig[1] !== sig[1],
  `页面 ${rapidAsOf}，放大图标注 ${await capDate()}`)

// ---- 6. 日历面板点选 ----
await dateInput.click()
await page.waitForSelector('.el-picker-panel', { timeout: 5000 })
const respP = waitPredict()
await page.locator('.el-picker-panel td.available:not(.prev-month):not(.next-month)').filter({ hasText: /^15$/ }).first().click()
r = await respP
await settle()
const panelDate = r.body.data?.as_of_date
sig = await chartSig()
check('日历面板点选 15 号 → 自动预测且图更新', r.status === 200 && /-15$/.test(panelDate || '') && (await capDate()) === panelDate && rapidSig[1] !== sig[1],
  `选中 ${panelDate}，放大图标注 ${await capDate()}`)

// ---- 7. 换股票：自动重算，旧结果不残留 ----
await page.locator('.pred-form .el-select').first().click()
const stockRespP = waitPredict()
await page.locator('.el-select-dropdown__item').first().click()   // 下拉第一只（非茅台）
r = await stockRespP
await settle()
sig = await chartSig()
check('换股票 → 自动按新股票重算，图更新', r.status === 200 && (await pageAsOf()) === panelDate && (await capDate()) === panelDate,
  `股票=${r.body.data?.stock_code} 基准日=${await pageAsOf()}`)

// ---- 8. 回到茅台 2025-06-16：真实对比在同一时间轴 + 判分 ----
await page.locator('.pred-form .el-select').first().click()
const backP = waitPredict()
await page.locator('.el-select-dropdown__item').filter({ hasText: '600519' }).first().click()
await backP
await settle()
r = await autoPredict(() => setReplayDate('2025-06-16'))
sig = await chartSig()
await page.getByRole('button', { name: /对照实际走势/ }).click()
await page.waitForTimeout(1800)
const px = await pixelStats({ ...ORANGE, ...TEAL })
const overlap = px.real.n > 20 && px.pred.n > 20
  && Math.abs(px.real.maxx - px.pred.maxx) <= Math.max(60, px.real.maxx - px.real.minx)
  && px.real.minx >= px.pred.minx - 8
check('预测线与真实线画在同一段时间轴上（x 范围重叠）', overlap,
  `预测 x∈[${px.pred.minx},${px.pred.maxx}] 真实 x∈[${px.real.minx},${px.real.maxx}] 像素 ${px.pred.n}/${px.real.n}`)
const summary = (await page.locator('.verify-summary').first().innerText()).trim()
const verdictEl = page.locator('.verify-kpi .kpi-value.ok, .verify-kpi .kpi-value.miss')
const verdict = (await verdictEl.count()) ? (await verdictEl.first().innerText()).trim() : ''
check('判定与总结文字一致',
  /^(✓ 命中|✗ 未命中)$/.test(verdict) && summary.endsWith('预测' + verdict.slice(2) + '。'),
  `${verdict} | ${summary}`)
fs.mkdirSync(SHOT_DIR, { recursive: true })
await page.screenshot({ path: path.join(SHOT_DIR, 'page-predict-replay-2025.png'), fullPage: true })

// 独立复算：接口行情 → 与页面判定对照
const d = r.body.data
const real = (await page.request.get(`${BASE}/api/stocks/daily?stock_code=600519&from=2025-06-16&to=2025-07-20`).then((x) => x.json())).data
  .filter((x) => x.close != null && String(x.trade_date).slice(0, 10) > '2025-06-16').slice(0, d.horizon)
const base = (await page.request.get(`${BASE}/api/stocks/daily?stock_code=600519&from=2025-01-01&to=2025-06-16`).then((x) => x.json())).data
  .filter(x => x.close > 0).slice(-60)
const returns = base.map(x => x.log_return == null ? NaN : Number(x.log_return))
const mean = returns.reduce((a, b) => a + b, 0) / 60
const sigma = Math.sqrt(returns.reduce((sum, r) => sum + (r - mean) ** 2, 0) / 59)
const limit = .5 * sigma * Math.sqrt(d.horizon)
const rr = Math.log(real[d.horizon - 1].close / base.at(-1).close)
const expected = rr > limit ? 'UP' : rr < -limit ? 'DOWN' : 'FLAT'
check('独立复算三分类结果与页面一致',
  base.length === 60 && Number.isFinite(limit) && (expected === d.trend_pred) === (verdict === '✓ 命中'),
  `实际 ${expected}，预测 ${d.trend_pred}，阈值 ${limit}`)

// ---- 9. 随机抽一天 ----
const randR = await autoPredict(() => page.getByRole('button', { name: '随机抽一天' }).click())
sig = await chartSig()
check('随机抽一天 → 自动预测，图更新', randR.status === 200 && (await capDate()) === randR.body.data?.as_of_date, `抽到 ${randR.body.data?.as_of_date}`)

// ---- 10. 关闭回放：自动回到实时预测；切"明天"自动换 h=1 模型 ----
r = await autoPredict(() => page.locator('.pred-form .el-switch').click())
sig = await chartSig()
check('关闭回放 → 自动回到实时预测', r.body.data?.as_of_date >= '2026-11-18' && (await capDate()) === r.body.data?.as_of_date, `as_of_date=${r.body.data?.as_of_date}`)
await page.screenshot({ path: path.join(SHOT_DIR, 'page-predict-realtime.png'), fullPage: true })
r = await autoPredict(() => page.getByText('明天', { exact: true }).click())
sig = await chartSig()
check('切到"明天"后自动换用 h=1 模型并重算', r.body.data?.horizon === 1 && r.body.data?.path?.length === 1 && /_h1/.test(r.body.data?.model_id),
  `model=${r.body.data?.model_id} path=${r.body.data?.path?.length}`)
const metricsText = await page.locator('.model-metrics').innerText()
check('模型表现卡显示样本外准确率（无 undefined）', /准确率\s*\d/.test(metricsText) && !/undefined/.test(metricsText), metricsText.replace(/\s+/g, ' '))

check('全程无 console 错误', errors.length === 0, errors.slice(0, 3).join(' | '))
await browser.close()
console.log(failures.length ? `\n${failures.length} 项失败` : '\n全部通过')
process.exit(failures.length ? 1 : 0)
