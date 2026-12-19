import test from 'node:test'
import assert from 'node:assert/strict'
import { actualTrend, priceAt, stateBands } from '../src/lib/stocks.js'

test('三分类对阈值和边界的处理与训练一致', () => {
  assert.equal(actualTrend(.01, .02, 1), 'FLAT')
  assert.equal(actualTrend(-.01, .02, 1), 'FLAT')
  assert.equal(actualTrend(.011, .02, 1), 'UP')
  assert.equal(actualTrend(-.011, .02, 1), 'DOWN')
  assert.equal(actualTrend(.011, .02, 5), 'FLAT')
  assert.equal(actualTrend(.011, null, 5), null)
})
test('累计对数收益反算为价格', () => {
  assert.equal(priceAt(100, Math.log(.85)), 85)
  assert.equal(priceAt(100, Math.log(1.25)), 125)
})
test('市场阶段的颜色附在起点，震荡段保持留白', () => {
  const bands = stateBands(['a','b','c','d'],['BEAR','BEAR','SIDE','BULL'])
  assert.equal(bands.length,2)
  assert.equal(bands[0][1].xAxis,'c')
  assert.notEqual(bands[0][0].itemStyle.color,bands[1][0].itemStyle.color)
})
