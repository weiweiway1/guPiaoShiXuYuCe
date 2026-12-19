import test from 'node:test'
import assert from 'node:assert/strict'
import { dateBefore, change, format, latestRequest, tone } from '../src/lib/market.js'
import { destination } from '../src/lib/session.js'

test('基于快照推算日历月，正确处理闰年、月末和跨年', () => {
  assert.equal(dateBefore('2024-03-31', 1), '2024-02-29')
  assert.equal(dateBefore('2024-02-29', 12), '2023-02-28')
  assert.equal(dateBefore('2025-01-01', 3), '2024-10-01')
})
test('零、缺失和下跌采用不同显示', () => {
  assert.equal(format(null, 2, '%'), '—')
  assert.equal(change(NaN), '—')
  assert.equal(change(-0.001), '0.00%')
  assert.equal(tone(0), '')
  assert.equal(tone(-1), 'down')
  assert.equal(change(3.5,' bp'), '+3.50 bp')
})
test('快速切换和离开页面均使旧请求作废', () => {
  const start = latestRequest()
  const first = start()
  const second = start()
  assert.ok(!first() && second())
  start()
  assert.ok(!second())
})
test('登录返回页保留筛选参数且遵循角色权限', () => {
  const router = {resolve: path => ({ name:'predict', fullPath:path, meta:{requiresAdmin:path === '/admin'} })}
  assert.equal(destination(router, '/predict?h=5', false), '/predict?h=5')
  assert.equal(destination(router, '/admin', false), '/predict')
  assert.equal(destination(router, '//example.org', true), '/admin')
})
