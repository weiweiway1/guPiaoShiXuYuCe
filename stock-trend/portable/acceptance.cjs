// Run with the bundled Node.js executable. All writes go into a disposable copy.
'use strict'
const fs = require('node:fs')
const path = require('node:path')
const os = require('node:os')
const { spawn } = require('node:child_process')
const { createInterface } = require('node:readline')
const { once } = require('node:events')
const { strict: assert } = require('node:assert')
const source = path.resolve(process.argv[2] || path.join(__dirname, '../artifact/release/service'))
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'local-forecast-'))
const id = '600519',
  day = '2026-10-16',
  expected = 1335,
  count = 31
let url,
  pin,
  service,
  token = '',
  requests = 0
async function start() {
  const child = (service = spawn(
    process.execPath,
    ['--disable-warning=ExperimentalWarning', path.join(tmp, 'server.cjs'), '--no-open'],
    { stdio: ['ignore', 'pipe', 'inherit'] },
  ))
  const out = createInterface({ input: child.stdout })
  for await (const line of out) {
    if (line.includes('http://')) url = line.slice(line.indexOf('http://')).trim()
    if (line.includes('PIN:')) {
      pin = line.split('PIN: ')[1].trim()
      child.stdout.resume()
      return
    }
  }
  throw Error('服务未启动')
}
async function stop() {
  if (!service || service.exitCode != null || service.signalCode) return
  const exited = once(service, 'exit')
  service.kill()
  await exited
  token = ''
}
async function post(route, data = {}, status = 200) {
  const res = await fetch(url + '/api/' + route, {
    method: 'POST',
    headers: { Origin: url, 'X-Session': token, 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
    signal: AbortSignal.timeout(15000),
  })
  const val = await res.json()
  assert.equal(res.status, status, route + ' ' + (val.error || ''))
  ++requests
  return val
}
async function check() {
  for (const f of ['market.sqlite', 'client.html', 'server.cjs', 'model-worker.cjs', 'model.json'])
    fs.copyFileSync(path.join(source, f), path.join(tmp, f))
  await start()
  assert.equal((await fetch(url)).status, 200)
  const q = { id, day }
  const cat = await post('catalog')
  const d = await post('dashboard', q)
  assert.equal(d.date, day)
  assert.equal((await post('analysis', q)).history.at(-1)[0], day)
  const first = await post('predict', q)
  assert.equal(first.actual, undefined)
  const replay = await post('replay', q)
  assert.deepEqual(first.values, replay.values)
  assert.equal(replay.actual[1].value, expected)
  const batch = await post('batch', q)
  assert.equal(batch.length, count)
  assert.deepEqual(
    batch.find((e) => e.id === id),
    first,
  )
  assert.equal((await post('export', q)).rows.at(-1)[0], day)
  assert.deepEqual((await post('experiments')).counts, cat.counts)
  await post('predict', { id, day: '2025-02-29' }, 400)
  await post('predict', { id: '999999' }, 400)
  await post('predict', { id, day: '2000-01-01' }, 400)
  await post('admin/model', { active: false }, 401)
  await post('login', { pin: '000000' }, 400)
  token = (await post('login', { pin })).session
  await post('admin/model', { active: false })
  await post('predict', q, 400)
  assert.equal((await post('dashboard', q)).date, day)
  await post('admin/model', { active: true })
  const before = await post('predict', { id })
  const csv = cat.template + '\n2026-12-29,1300,1310,1250,1280,450000,0.005'
  await post('admin/import', { id, csv: csv + '\n2026-12-30,broken' }, 400)
  assert.deepEqual(before, await post('predict', { id }))
  await post('admin/import', { id, csv })
  await post('admin/import', { id, csv }, 400)
  assert.equal((await post('predict', { id })).date, '2026-12-29')
  assert.deepEqual(before, await post('predict', { id, day: before.date }))
  await post('logout')
  await post('admin/reset', {}, 401)
  await stop()
  await start()
  assert.equal((await post('predict', { id })).date, '2026-12-29')
  token = (await post('login', { pin })).session
  await post('admin/reset')
  assert.deepEqual(before, await post('predict', { id }))
  assert((await post('history')).length >= 25)
  assert.equal((await post('models')).active, true)
  console.log('PASS', cat.product, requests, 'requests, replay, import, restart, restore')
  if (process.argv.includes('--benchmark')) {
    console.log('route,repetition,ms')
    for (const method of ['dashboard', 'predict', 'batch', 'replay']) {
      const times = []
      for (let i = 0; i < 110; ++i) {
        const t = performance.now()
        const r = await post(method, q)
        const ms = performance.now() - t
        if (method === 'predict') assert.deepEqual(r, first)
        if (i >= 10) {
          times.push(ms)
          console.log([method, i - 9, ms.toFixed(5)].join(','))
        }
      }
      times.sort((a, b) => a - b)
      console.error(
        method,
        'median',
        ((times[49] + times[50]) / 2).toFixed(3),
        'p95',
        times[94].toFixed(3),
        'ms',
      )
    }
  }
}
check()
  .catch((e) => {
    console.error(e)
    process.exitCode = 1
  })
  .finally(async () => {
    await stop()
    fs.rmSync(tmp, { recursive: true, force: true, maxRetries: 5, retryDelay: 180 })
  })
