// 论文截图：登录 / 仪表盘 / 趋势分析 / 趋势预测（实时、回放）/ 模型对比 / 系统管理
// 运行（frontend 目录下，系统已启动）：node shot_thesis.mjs
import { chromium } from 'playwright'
import path from 'node:path'
import fs from 'node:fs'

const BASE = 'http://127.0.0.1:8090'
const OUT = path.resolve('../../论文/figures/pages')
fs.mkdirSync(OUT, { recursive: true })
const browser = await chromium.launch()
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
const errors = []

// 1) 登录页（未登录）
{
  const p = await ctx.newPage()
  await p.goto(BASE + '/login', { waitUntil: 'networkidle' })
  await p.waitForTimeout(600)
  await p.screenshot({ path: path.join(OUT, 'login.png') })
  await p.close()
}

// 2) 登录态（接口真实登录，注入 localStorage）
const page = await ctx.newPage()
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
page.on('pageexception', (e) => errors.push('EXC ' + e.message))
const login = await page.request.post(BASE + '/api/auth/login', { data: { username: 'admin', password: 'admin123' } })
const { token, ...user } = (await login.json()).data
await page.addInitScript(([t, u]) => { localStorage.setItem('token', t); localStorage.setItem('user', u) }, [token, JSON.stringify(user)])

const shot = async (name, y = 0, wait = 900) => {
  await page.evaluate((yy) => window.scrollTo(0, yy), y)
  await page.waitForTimeout(wait)
  await page.screenshot({ path: path.join(OUT, name + '.png') })
}
const go = async (route) => { await page.goto(BASE + route, { waitUntil: 'networkidle' }); await page.waitForTimeout(1500) }

// 全股票池批量预测，让仪表盘有汇总数据
const batch = await page.request.post(BASE + '/api/predict/batch', { headers: { Authorization: 'Bearer ' + token }, data: { model_id: 'lstm_h5', horizon: 5 } })
console.log('batch', batch.status())

await go('/')
await shot('dashboard')
await shot('dashboard_2', 640)
await go('/analysis')
await shot('analysis')
await shot('analysis_2', 640)
await go('/models')
await shot('models')
await shot('models_2', 700)
await shot('models_3', 1400)
await go('/admin')
await shot('admin')
await shot('admin_2', 640)
await go('/predict')
await page.waitForTimeout(2500)
await shot('predict')
await shot('predict_2', 560)
await page.evaluate(() => { const sw = document.querySelector('.replay-switch input, .el-switch input'); if (sw) sw.click() })
await page.waitForTimeout(2500)
await shot('replay')
await shot('replay_2', 560)
await browser.close()
console.log('errors:', errors.length, errors.slice(0, 5))
