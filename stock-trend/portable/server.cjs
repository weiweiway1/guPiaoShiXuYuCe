const fs = require('node:fs'),
  http = require('node:http')
const { fork, spawn } = require('node:child_process')
const { DatabaseSync } = require('node:sqlite')
const { randomBytes, randomInt } = require('node:crypto')
const db = new DatabaseSync(__dirname + '/market.sqlite', { readOnly: true })
const local = new DatabaseSync(__dirname + '/local.sqlite')
local.exec(`PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; CREATE TABLE IF NOT EXISTS additions (code TEXT,day TEXT,payload TEXT,PRIMARY KEY(code,day));
CREATE TABLE IF NOT EXISTS actions (id INTEGER PRIMARY KEY,stamp TEXT DEFAULT (datetime('now','localtime')),route TEXT,code TEXT,day TEXT,status INTEGER,ms REAL);
CREATE TABLE IF NOT EXISTS predictions (id INTEGER PRIMARY KEY,stamp TEXT DEFAULT (datetime('now','localtime')),route TEXT,result TEXT);`)
const read = (key) => JSON.parse(db.prepare('SELECT data FROM config WHERE name=?').get(key).data)
const title = read('title'),
  data = read('catalog'),
  stats = read('metrics')
for (const { code, values_json } of db
  .prepare('SELECT code,values_json FROM observations ORDER BY day')
  .iterate()) {
  data.assets[code].rows.push(JSON.parse(values_json))
}
function persist(code, rows) {
  if (!rows) return local.exec('DELETE FROM additions')
  local.exec('BEGIN IMMEDIATE')
  try {
    const insert = local.prepare('INSERT INTO additions VALUES (?,?,?)')
    for (const row of rows) insert.run(code, row[0], JSON.stringify(row))
    local.exec('COMMIT')
  } catch (e) {
    local.exec('ROLLBACK')
    throw e
  }
}
const child = fork(__dirname + '/model-worker.cjs', [], {
  stdio: ['ignore', 'inherit', 'inherit', 'ipc'],
})
let seq = 0,
  ready = false
const pending = new Map()
function infer(queries) {
  if (!ready || !child.connected) throw Error('推理进程不可用，请重启服务')
  const key = ++seq
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      pending.delete(key)
      reject(Error('预测超时'))
    }, 15000)
    pending.set(key, ({ data, error }) => {
      clearTimeout(timer)
      if (error) reject(Error(error))
      else resolve(data)
    })
    child.send({ seq: key, queries })
  })
}
const handle = createMarket(data, stats, infer, persist)
for (const row of local.prepare('SELECT * FROM additions ORDER BY day').iterate()) {
  data.assets[row.code].rows.push(JSON.parse(row.payload))
}
const page = fs.readFileSync(__dirname + '/client.html')
const pin = String(randomInt(100000, 1000000)),
  tokens = new Map()
let origin,
  attempts = 0
const server = http.createServer(async (req, res) => {
  res.setHeader('Cache-Control', 'no-store')
  res.setHeader('X-Content-Type-Options', 'nosniff')
  res.setHeader('X-Frame-Options', 'DENY')
  if ('http://' + req.headers.host !== origin) return res.writeHead(403).end()
  if (req.url === '/' && req.method === 'GET')
    return res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' }).end(page)
  if (req.url === '/favicon.ico') return res.writeHead(204).end()
  if (
    req.method !== 'POST' ||
    req.headers.origin !== origin ||
    req.headers['content-type'] !== 'application/json' ||
    !/^\/api\/[a-z]+(\/[a-z]+)?$/.test(req.url)
  )
    return res.writeHead(403).end()
  const path = req.url.slice(5),
    start = performance.now(),
    token = req.headers['x-session']
  let status = 200,
    q = {},
    result
  try {
    let body = ''
    req.setEncoding('utf8')
    for await (const chunk of req) {
      body += chunk
      if (body.length > 350000) throw Error('单次请求过大')
    }
    q = JSON.parse(body)
    if (!q || typeof q !== 'object' || Array.isArray(q)) throw Error('需要对象参数')
    if (path === 'login') {
      if (attempts >= 8) throw Error('尝试次数过多，请重启服务')
      if (q.pin !== pin) {
        attempts++
        throw Error('请核对启动窗口内的管理码')
      }
      attempts = 0
      for (const [id, until] of tokens) if (until <= Date.now()) tokens.delete(id)
      const key = randomBytes(24).toString('hex')
      tokens.set(key, Date.now() + 3600000)
      result = { session: key }
    } else if (path === 'logout') {
      tokens.delete(token)
      result = { ok: true }
    } else if (path === 'history') {
      result = local.prepare('SELECT * FROM actions ORDER BY id DESC LIMIT 40').all()
    } else {
      if (path.startsWith('admin/') && !(tokens.get(token) > Date.now())) {
        status = 401
        throw Error('请先输入启动窗口显示的管理码')
      }
      result = await handle(path, q)
      if (['batch', 'predict', 'replay'].includes(path))
        local
          .prepare('INSERT INTO predictions(route,result) VALUES(?,?)')
          .run(path, JSON.stringify(result))
    }
  } catch (e) {
    if (status === 200) status = 400
    result = { error: e.message }
  }
  const ms = Number((performance.now() - start).toFixed(2))
  try {
    local
      .prepare('INSERT INTO actions(route,code,day,status,ms) VALUES(?,?,?,?,?)')
      .run(path, String(q?.id || '').slice(0, 8), String(q?.day || '').slice(0, 10), status, ms)
  } catch {
    console.error('操作记录未写入，请确认磁盘可写')
  }
  console.log(status, req.url, ms + ' ms')
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' }).end(JSON.stringify(result))
})
child.on('message', (m) => {
  if (m.ready) {
    ready = true
    server.listen(0, '127.0.0.1', () => {
      origin = 'http://127.0.0.1:' + server.address().port
      console.log(
        '\n' +
          title +
          '   ' +
          origin +
          '\n管理码 / Admin PIN: ' +
          pin +
          '\n请保持窗口开启。退出请按 Ctrl+C。\n',
      )
      if (!process.argv.includes('--no-open')) {
        const win = process.platform === 'win32'
        const browser = spawn(
          win ? 'rundll32.exe' : process.platform === 'darwin' ? 'open' : 'xdg-open',
          win ? ['url.dll,FileProtocolHandler', origin] : [origin],
          { stdio: 'ignore', detached: true },
        )
        browser.on('error', () => console.log('请手动用浏览器打开上方地址'))
        browser.unref()
      }
    })
  } else {
    pending.get(m.seq)?.(m)
    pending.delete(m.seq)
  }
})
child.on('exit', () => {
  ready = false
  for (const cb of pending.values()) cb({ error: '推理进程已断开' })
  pending.clear()
  if (!server.listening) process.exit(1)
})
process.on('SIGINT', () => process.exit(0))
process.on('exit', () => {
  if (child.connected) child.kill()
  local.close()
  db.close()
})
