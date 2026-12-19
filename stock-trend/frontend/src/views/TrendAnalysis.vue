<template>
  <div>

    <el-card class="page-card" shadow="hover">
      <template #header>
        <div class="kline-header">
          <div>
            <span class="card-title">{{ currentName }} K 线走势</span>
            <span class="text-muted" style="margin-left: 8px">均线 5 / 20 / 60 日 · 底色表示市场状态，标记表示涨跌停</span>
          </div>
          <div class="kline-select">
            <el-select v-model="selected" filterable placeholder="选择股票" style="width: min(100%,300px)" @change="loadMain">
              <el-option v-for="s in store.stocks" :key="s.stock_code"
                         :label="`${s.stock_code} ${s.name}（${s.industry}）`" :value="s.stock_code" />
            </el-select>
            <el-radio-group v-model="range" size="small" @change="loadMain">
              <el-radio-button value="3">3 月</el-radio-button>
              <el-radio-button value="6">半年</el-radio-button>
              <el-radio-button value="12">1 年</el-radio-button>
              <el-radio-button value="36">3 年</el-radio-button>
            </el-radio-group>
            <el-button :disabled="busy || !state.k.dates.length" @click="exportBars">导出日线</el-button>
          </div>
        </div>
      </template>
      <div v-if="busy" class="skeleton">正在加载行情…</div>
      <div v-else-if="!state.k.dates.length" class="empty">暂无行情 <button class="link-button" @click="loadMain">重试</button></div>
      <div v-show="!busy && state.k.dates.length" ref="klineEl" class="chart-box tall"></div>
    </el-card>

    <el-row :gutter="16">
      <el-col :span="12">
        <el-card class="page-card" shadow="hover">
          <template #header>
            <span class="card-title">全股票池 5 日动量热力图</span>
            <span class="text-muted" style="margin-left: 8px">每格 = 某股票某日的近 5 日累计收益</span>
          </template>
          <div v-if="!state.momRows.length" class="empty">
            <span v-if="marketBusy">正在加载…</span>
            <span v-else>暂无数据 <button class="link-button" @click="loadMarket">重试</button></span>
          </div>
          <div v-show="state.momRows.length" role="img" aria-label="股票池 5 日动量热力图" ref="momEl" class="chart-box" style="height: 540px"></div>
          <div class="text-muted">读法：同一行看某股票的动量变化（深红表示较强的正动量），纵向对比不同股票强弱。红=上涨动能，绿=下跌动能，白=平稳</div>
        </el-card>
      </el-col>
      <el-col :span="12">
        <el-card class="page-card" shadow="hover">
          <template #header>
            <span class="card-title">跨股收益相关矩阵</span>
            <span class="text-muted" style="margin-left: 8px">近 60 交易日日收益相关性</span>
          </template>
          <div v-if="!state.corr?.stocks?.length" class="empty">
            <span v-if="marketBusy">正在加载…</span>
            <span v-else>暂无数据 <button class="link-button" @click="loadMarket">重试</button></span>
          </div>
          <div v-show="state.corr?.stocks?.length" role="img" aria-label="股票日收益相关矩阵" ref="corrEl" class="chart-box" style="height: 500px"></div>
          <div class="text-muted" style="margin: 4px 0 8px">蓝色表示正相关，橙色表示负相关。仅使用双方都有收益记录的日期。</div>
          <el-table :data="topPairs" size="small" height="170" v-if="topPairs.length">
            <el-table-column type="index" label="#" width="40" />
            <el-table-column label="高相关股票对">
              <template #default="{ row }">{{ row.a }} × {{ row.b }}</template>
            </el-table-column>
            <el-table-column label="相关系数" width="90" align="right">
              <template #default="{ row }">{{ row.c.toFixed(2) }}</template>
            </el-table-column>
            <el-table-column prop="hint" label="含义" />
          </el-table>
        </el-card>
      </el-col>
    </el-row>

    <el-card class="page-card" shadow="hover">
      <template #header>
        <span class="card-title">量价关系散点</span>
        <span class="text-muted" style="margin-left: 8px">近 60 个交易日 · 横轴为成交量对数变化率，纵轴为日对数收益率</span>
      </template>
      <div v-if="!state.vpRows.length" class="empty">
        <span v-if="marketBusy">正在加载…</span>
        <span v-else>暂无数据 <button class="link-button" @click="loadMarket">重试</button></span>
      </div>
      <div v-show="state.vpRows.length" role="img" aria-label="量价对数变化散点图" ref="vpEl" class="chart-box"></div>
      <div class="text-muted">读法：右上是<b>放量上涨</b>，左下是<b>缩量下跌</b>，右下是<b>放量下跌</b>，左上是<b>缩量上涨</b>。</div>
    </el-card>
  </div>
</template>

<script setup>
import { downloadCsv } from '../lib/csv'
function exportBars() {
  const { dates, ohlc, v } = state.k
  const rows = dates.map((day, i) => [day, ...ohlc[i], v[i]])
  downloadCsv(selected.value + '-' + dates.at(-1), [['交易日', '开盘', '收盘', '最低', '最高', '成交量'], ...rows])
}

import { useRoute } from 'vue-router'
import { dateBefore, latestRequest } from '../lib/market'
import { stateBands } from '../lib/stocks'
import { reactive, ref, computed, onMounted, onBeforeUnmount } from 'vue'
import api from '../api'
import { useAppStore } from '../stores/app'
import { useChart } from '../composables/useChart'

const store = useAppStore()
const requested = useRoute().query.stock
const selected = ref(store.stockLabels[requested] ? requested : store.stockLabels['600519'] ? '600519' : store.stocks[0]?.stock_code)
const start = latestRequest()
const busy = ref(false)
const marketBusy = ref(false)
const range = ref('12')
const state = reactive({ k: { dates: [], ohlc: [], v: [], states: [], limits: [] }, momRows: [], vpRows: [], corr: null })
const topPairs = ref([])

const currentName = computed(() => {
  const s = store.stocks.find((x) => x.stock_code === selected.value)
  return s ? `${s.stock_code} ${s.name}` : selected.value
})

// ---- K 线 + MA + 成交量（ECharts 官方 candlestick 模式 + A股红涨绿跌） ----
function ma(data, n) {
  const out = []
  for (let i = 0; i < data.length; i++) {
    if (i < n - 1) { out.push(null); continue }
    let s = 0
    for (let j = i - n + 1; j <= i; j++) s += data[j][1]   // 收盘价
    out.push(+(s / n).toFixed(2))
  }
  return out
}

const { el: klineEl, render: renderKline } = useChart(() => {
  const markAreas = stateBands(state.k.dates, state.k.states)
  // 涨跌停标记（markPoint：红色=涨停，绿色=跌停）
  const limitPoints = state.k.limits
    .map((lim, i) => (lim ? { coord: [state.k.dates[i], state.k.ohlc[i][3]], value: lim === 'up' ? '涨' : '跌', itemStyle: { color: lim === 'up' ? '#e74c3c' : '#16a085' } } : null))
    .filter(Boolean)

  return {
    grid: [
      { left: 68, right: 24, top: 36, height: '51%' },
      { left: 68, right: 24, top: '73%', height: '13%' },
    ],
    tooltip: { trigger: 'axis', axisPointer: { type: 'cross' } },
    legend: { type: 'scroll', top: 4, textStyle: { fontSize: 11 } },
    xAxis: [
      { type: 'category', data: state.k.dates, boundaryGap: true, axisLabel: { fontSize: 10 } },
      { type: 'category', gridIndex: 1, data: state.k.dates, axisLabel: { show: false } },
    ],
    yAxis: [
      { scale: true, splitLine: { lineStyle: { color: '#ecf0f1' } } },
      { gridIndex: 1, axisLabel: { formatter: (v) => (v / 1e4).toFixed(0) + '万' }, splitLine: { show: false } },
    ],
    dataZoom: [
      { type: 'inside', xAxisIndex: [0, 1], start: 0, end: 100 },
      { type: 'slider', xAxisIndex: [0, 1], start: 0, end: 100, height: 16, bottom: 4 },
    ],
    series: [
      {
        name: 'K线', type: 'candlestick', data: state.k.ohlc,
        itemStyle: { color: '#e74c3c', color0: '#16a085', borderColor: '#c0392b', borderColor0: '#149174' },
        barMaxWidth: 10,
        markArea: { silent: true, data: markAreas },
        markPoint: { data: limitPoints, symbolSize: 22, label: { fontSize: 9, color: '#fff' } },
      },
      { name: 'MA5', type: 'line', data: ma(state.k.ohlc, 5), showSymbol: false, lineStyle: { width: 1.4 }, itemStyle: { color: '#e67e22' } },
      { name: 'MA20', type: 'line', data: ma(state.k.ohlc, 20), showSymbol: false, lineStyle: { width: 1.4 }, itemStyle: { color: '#409eff' } },
      { name: 'MA60', type: 'line', data: ma(state.k.ohlc, 60), showSymbol: false, lineStyle: { width: 1.4 }, itemStyle: { color: '#9b59b6' } },
      {
        name: '成交量', type: 'bar', xAxisIndex: 1, yAxisIndex: 1, data: state.k.v,
        itemStyle: { color: 'rgba(44,62,80,0.45)' },
      },
    ],
  }
})

const { el: momEl, render: renderMom } = useChart(() => {
  const m = state.momRows
  if (!m.length) return {}
  const dates = [...new Set(m.map((r) => r.d))].sort()
  const stocks = [...new Set(m.map((r) => r.c))]
  const data = m.map((r) => [dates.indexOf(r.d), stocks.indexOf(r.c), +(r.v * 100).toFixed(2)])
  return {
    grid: { left: 74, right: 16, top: 14, bottom: 94 },
    tooltip: {
      position: 'top',
      formatter: (p) => `${store.stockLabels[stocks[p.data[1]]] || ''}（${stocks[p.data[1]]}）<br/>${dates[p.data[0]]}：5日动量 ${p.data[2]}%`,
    },
    xAxis: { type: 'category', data: dates, axisLabel: { rotate: 45, fontSize: 9 }, splitArea: { show: true, areaStyle: { color: ['#fafbfc', '#f0f2f5'] } } },
    yAxis: { type: 'category', data: stocks, axisLabel: { fontSize: 9, formatter: (v) => store.stockLabels[v] || v }, splitArea: { show: true, areaStyle: { color: ['#fafbfc', '#f0f2f5'] } } },
    visualMap: {
      min: -15, max: 15, calculable: true, orient: 'horizontal', left: 'center', bottom: 4,
      textStyle: { fontSize: 10 },
      inRange: { color: ['#16a085', '#ffffff', '#e74c3c'] },
      formatter: (v) => v + '%',
    },
    series: [{ type: 'heatmap', data, label: { show: false }, itemStyle: { borderColor: '#fff', borderWidth: 1 } }],
  }
})

const { el: corrEl, render: renderCorr } = useChart(() => {
  const c = state.corr
  if (!c) return {}
  const labels = c.stocks.map((s) => store.stockLabels[s] || s)
  const data = []
  for (let i = 0; i < c.stocks.length; i++)
    for (let j = 0; j < c.stocks.length; j++)
      if (c.matrix[i][j] != null) data.push([j, i, +c.matrix[i][j].toFixed(2)])
  return {
    grid: { left: 88, right: 30, top: 26, bottom: 110 },
    tooltip: {
      position: 'top',
      formatter: (p) => `${labels[p.data[1]]} × ${labels[p.data[0]]}<br/>相关系数 ${p.data[2]}`,
    },
    xAxis: { type: 'category', data: labels, axisLabel: { rotate: 60, fontSize: 10 } },
    yAxis: { type: 'category', data: labels, axisLabel: { fontSize: 10 } },
    visualMap: { min: -1, max: 1, orient: 'horizontal', left: 'center', bottom: 24, textStyle: { fontSize: 10 }, inRange: { color: ['#dc8543', '#f5f7fa', '#3159cf'] } },
    series: [{ type: 'heatmap', data, label: { show: false }, itemStyle: { borderColor: '#fff', borderWidth: 1 } }],
  }
})

/** 高相关股票对 TOP10（矩阵人读不动，表格人人都懂） */
function computeTopPairs() {
  const c = state.corr
  if (!c) { topPairs.value = []; return }
  const pairs = []
  for (let i = 0; i < c.stocks.length; i++) {
    for (let j = i + 1; j < c.stocks.length; j++) {
      const v = c.matrix[i][j]
      if (v >= 0.45) pairs.push({ a: store.stockLabels[c.stocks[i]] || c.stocks[i], b: store.stockLabels[c.stocks[j]] || c.stocks[j], c: v })
    }
  }
  pairs.sort((x, y) => y.c - x.c)
  topPairs.value = pairs.slice(0, 10).map((p) => ({ ...p, hint: p.c > 0.6 ? '较强正相关' : '中等正相关' }))
}

const { el: vpEl, render: renderVp } = useChart(() => {
  const rows = state.vpRows
  // 四象限着色：右上放量上涨（红）、左下缩量下跌（绿）、右下放量下跌（橙）、左上缩量上涨（蓝灰）
  const colorOf = (x, y) => (x >= 0 && y >= 0 ? '#e74c3c' : x < 0 && y < 0 ? '#16a085' : x >= 0 && y < 0 ? '#e67e22' : '#7f8c8d')
  return {
    grid: { left: 64, right: 24, top: 34, bottom: 56 },
    tooltip: {
      formatter: (p) => {
        const r = rows[p.dataIndex]
        return `${store.stockLabels[r.asset_code] || r.asset_code}（${r.trade_date}）<br/>日对数收益 ${(r.log_return * 100).toFixed(2)}% / 量对数变化 ${(r.vol_chg * 100).toFixed(1)}%`
      },
    },
    xAxis: { type: 'value', axisLabel: { formatter: (v) => (v * 100).toFixed(0) + '%' } },
    yAxis: { type: 'value', axisLabel: { formatter: (v) => (v * 100).toFixed(0) + '%' } },
    series: [
      {
        type: 'scatter', symbolSize: 5,
        data: rows.map((r, i) => ({ value: [r.vol_chg, r.log_return], itemStyle: { color: colorOf(r.vol_chg, r.log_return), opacity: 0.6 } })),
        markLine: {
          silent: true, symbol: 'none',
          lineStyle: { color: '#bdc3c7', type: 'dashed' },
          data: [{ xAxis: 0 }, { yAxis: 0 }],
        },
      },
    ],
    graphic: [
      { type: 'text', right: 60, top: 44, style: { text: '放量上涨', fill: '#e74c3c', fontSize: 11 } },
      { type: 'text', left: 80, bottom: 70, style: { text: '缩量下跌', fill: '#16a085', fontSize: 11 } },
      { type: 'text', right: 60, bottom: 70, style: { text: '放量下跌', fill: '#e67e22', fontSize: 11 } },
      { type: 'text', left: 80, top: 44, style: { text: '缩量上涨', fill: '#7f8c8d', fontSize: 11 } },
    ],
  }
})

async function loadMain() {
  if (!selected.value) return
  const current = start()
  const end = store.dataMeta?.max_date
  const from = dateBefore(end, +range.value)
  busy.value = true
  try {
    const [daily, idx] = await Promise.all([
      api.stockDaily(selected.value, from, end), api.indexDaily(from),
    ])
    if (!current()) return
    const rows = daily.data.filter(r => r.close > 0)
    const states = new Map(idx.data.map(r => [r.trade_date, r.market_state]))
    state.k = {
      dates:rows.map(r => r.trade_date),
      ohlc:rows.map(r => [r.open, r.close, r.low, r.high]),
      v:rows.map(r => r.volume ?? null),
      states:rows.map(r => states.get(r.trade_date)),
      limits:rows.map(r => r.limit_hit?.endsWith('_UP') ? 'up' : r.limit_hit?.endsWith('_DOWN') ? 'down' : null),
    }
    busy.value = false
    renderKline()
  } catch {
    if (current()) {
      busy.value = false
      state.k.dates = []
    }
  }
}

// 全市场图与个股选择无关。三个面板可以独立加载、独立失败。
async function loadMarket() {
  if (marketBusy.value) return
  marketBusy.value = true
  const [mom, corr, vp] = await Promise.allSettled([api.momentum(120), api.correlation(60), api.volumePrice(60)])
  const rows = mom.value?.data || []
  const days = [...new Set(rows.map(r => r.trade_date))].sort().reverse()
  const keep = new Set(days.filter((_, i) => i % 2 === 0))
  state.momRows = rows.filter(r => keep.has(r.trade_date))
    .map(r => ({ c:r.stock_code, d:r.trade_date, v:r.mom_5 }))
  state.corr = corr.value?.data || null
  state.vpRows = vp.value?.data || []
  marketBusy.value = false
  renderMom()
  renderCorr()
  computeTopPairs()
  renderVp()
}
onBeforeUnmount(start)
onMounted(() => Promise.all([loadMain(), loadMarket()]))
</script>

<style scoped>
.kline-header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; }
.kline-select { display:flex; align-items:center; flex-wrap:wrap; gap:12px; max-width:100% }
</style>
