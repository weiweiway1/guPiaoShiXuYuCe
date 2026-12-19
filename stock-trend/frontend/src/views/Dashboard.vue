<template>
  <MetricStrip :items="metrics" />
  <div v-if="failed" class="notice" role="alert">部分行情未能加载。<button class="link-button" @click="load">重试</button></div>
  <div class="board">
    <section class="panel">
      <header class="panel-head"><h2>沪深 300 <span class="text-muted">日线</span></h2><Periods v-model="months" /></header>
      <div v-if="visible.length" ref="indexEl" class="chart-box tall" role="img" aria-label="沪深 300 指数日 K 线及成交量"></div>
      <div v-else class="empty">{{ busy ? '正在加载行情…' : '暂无指数行情' }}</div>
      <div class="text-muted">红涨绿跌 · 底色标注牛市与熊市区间，留白为震荡或状态未知</div>
    </section>
    <section class="panel">
      <header class="panel-head">
        <h2>样本股涨跌榜</h2>
        <div class="periods" role="group" aria-label="排序方向">
          <button :aria-pressed="!asc" @click="asc = false">涨幅</button>
          <button :aria-pressed="asc" @click="asc = true">跌幅</button>
        </div>
      </header>
      <div class="table-wrap ranking" v-if="ranking.length">
        <table class="market-table">
          <thead><tr><th>股票</th><th>收盘价</th><th>涨跌幅</th></tr></thead>
          <tbody><tr v-for="r in sorted" :key="r.stock_code">
            <td><RouterLink :to="{path:'/analysis',query:{stock:r.stock_code}}">{{ r.name }}</RouterLink>
              <small>{{ r.stock_code }} · {{ r.industry }}</small></td>
            <td>{{ format(r.close) }}</td>
            <td><span class="delta" :class="tone(r.pct_chg)">{{ change(r.pct_chg) }}</span></td>
          </tr></tbody>
        </table>
      </div>
      <div v-else class="empty">{{ busy ? '正在加载…' : '暂无有效行情' }}</div>
    </section>
  </div>
  <div class="board results">
    <section class="panel">
      <header class="panel-head"><h2>趋势分布</h2><span class="text-muted">{{ summary.as_of_date }}</span></header>
      <template v-if="summary.total">
        <div class="ring">
          <div ref="pieEl" class="chart-box" role="img" aria-label="按预测记录汇总的三类信号分布"></div>
          <div class="count"><strong>{{ summary.total }}</strong>条预测</div>
        </div>
        <div class="legend"><span v-for="s in groups" :key="s.name"><i :style="{background:s.itemStyle.color}" />{{ s.name }} <b>{{ s.value }}</b></span></div>
      </template>
      <div class="empty" v-else>暂无预测记录<RouterLink to="/predict">发起趋势预测 ↗</RouterLink></div>
    </section>
    <section class="panel">
      <header class="panel-head"><h2>高置信信号</h2><span class="text-muted">按上涨或下跌概率的较大值排序 · 最多 10 条</span></header>
      <div class="table-wrap" v-if="signals.length">
        <table class="market-table">
          <thead><tr><th>股票</th><th>模型</th><th>预测期</th><th>分类</th><th>方向概率</th><th>对数收益中位数</th></tr></thead>
          <tbody><tr v-for="r in signals" :key="[r.stock_code,r.model_id,r.horizon].join('/')">
            <td><RouterLink :to="{path:'/predict',query:{stock:r.stock_code,model:r.model_id,h:r.horizon}}">{{ r.name || r.stock_code }} ↗</RouterLink></td>
            <td>{{ r.model_id }}</td><td>{{ r.horizon }} 日</td>
            <td :class="{up:r.trend_pred==='UP', down:r.trend_pred==='DOWN'}">{{ trend(r.trend_pred) }}</td>
            <td>{{ format(100 * Math.max(r.prob_up,r.prob_down), 1, '%') }}</td>
            <td>{{ percent(r.ret_pred) }}</td>
          </tr></tbody>
        </table>
      </div>
      <div v-else class="empty">生成预测后，可在这里查看各模型的信号。</div>
    </section>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import api from '../api'
import { useAppStore } from '../stores/app'
import { useChart } from '../composables/useChart'
import { change, format, tone, dateBefore, finite } from '../lib/market'
import { trend, percent, stateBands } from '../lib/stocks'
import MetricStrip from '../components/MetricStrip.vue'
import Periods from '../components/Periods.vue'

const store = useAppStore()
const summary = computed(() => store.overview?.summary || {})
const signals = computed(() => store.overview?.high_confidence || [])
const index = computed(() => store.overview?.index || {})
const ranking = ref([])
const history = ref([])
const months = ref(12)
const asc = ref(false)
const busy = ref(true)
const failed = ref(false)
const end = index.value.trade_date || store.dataMeta?.max_date
const sorted = computed(() => [...ranking.value].sort((a,b) => {
  if (!finite(a.pct_chg)) return finite(b.pct_chg) ? 1 : 0
  if (!finite(b.pct_chg)) return -1
  return (a.pct_chg - b.pct_chg) * (asc.value ? 1 : -1)
}))
const visible = computed(() => {
  const start = dateBefore(end, months.value)
  return history.value.filter(r => r.trade_date >= start)
})
const groups = computed(() => [
  { name:'上涨', value:summary.value.up || 0, itemStyle:{ color:'#d54a5a' } },
  { name:'震荡', value:summary.value.flat || 0, itemStyle:{ color:'#819aca' } },
  { name:'下跌', value:summary.value.down || 0, itemStyle:{ color:'#009778' } },
])
const metrics = computed(() => {
  const day = index.value
  const s = summary.value
  const valid = ranking.value.filter(r => finite(r.pct_chg))
  const up = valid.filter(r => r.pct_chg > 0).length
  const down = valid.filter(r => r.pct_chg < 0).length
  return [
    { label:'沪深 300', code:'000300', value:format(day.close), unit:'点', note:'日涨跌 ' + change(day.pct_chg), trace:history.value.map(r => r.close).filter(finite) },
    { label:'单日涨跌幅', code:'1D', value:format(day.pct_chg,2,'',true), unit:'%', tone:tone(day.pct_chg), note:day.trade_date || '暂无行情', trace:history.value.map(r => r.pct_chg).filter(finite) },
    { label:'上涨 / 下跌', code:'股票池', value:valid.length ? up + ' / ' + down : '—', note:store.stocks.length + ' 只样本股 · ' + store.industries.length + ' 个行业' },
    { label:'看涨 / 看跌', code:'模型信号', value:s.total ? s.up + ' / ' + s.down : '—', note:s.as_of_date ? '预测基准日 ' + s.as_of_date : '暂无预测记录' },
  ]
})

const { el:indexEl, render } = useChart(() => {
  const rows = visible.value
  const dates = rows.map(r => r.trade_date)
  const axis = { type:'category', data:dates, boundaryGap:true }
  return {
    grid:[{ left:58,right:13,top:14,height:'58%' }, { left:58,right:13,top:'74%',height:'12%' }],
    tooltip:{ trigger:'axis',axisPointer:{ type:'cross' } }, axisPointer:{ link:[{ xAxisIndex:'all' }] },
    xAxis:[{ ...axis, axisLabel:{ formatter:d => d.slice(5) } }, { ...axis, gridIndex:1, axisLabel:{ show:false } }],
    yAxis:[{ scale:true },{ gridIndex:1, splitNumber:2, axisLabel:{ formatter:v => +(v / 1e8).toFixed(2) + '亿' } }],
    dataZoom:[{ type:'inside',xAxisIndex:[0,1] }, { type:'slider',xAxisIndex:[0,1],height:18,bottom:6 }],
    series:[
      { name:'沪深 300',type:'candlestick',data:rows.map(r => [r.open,r.close,r.low,r.high]),barMaxWidth:13,
        itemStyle:{ color:'#e74c3c',color0:'#16a085',borderColor:'#cc384c',borderColor0:'#008464' },
        markArea:{ silent:true, data:stateBands(dates,rows.map(r => r.market_state)) } },
      { name:'成交量',type:'bar',xAxisIndex:1,yAxisIndex:1,
        data:rows.map(r => ({value:r.volume,itemStyle:{color:r.close >= r.open ? '#ed9a9e' : '#66c4ad'}})) },
    ],
  }
})
const { el:pieEl } = useChart(() => ({
  tooltip:{ trigger:'item', formatter:'{b} · {c} 条 ({d}%)' },
  series:[{ type:'pie', radius:['68%','85%'], padAngle:2, label:{show:false}, data:groups.value }],
}))
watch(months, render)
async function load() {
  busy.value = true
  const [daily, ranks] = await Promise.allSettled([api.indexDaily(dateBefore(end, 12)), api.ranking()])
  failed.value = !daily.value || !ranks.value
  history.value = daily.value?.data || []
  ranking.value = ranks.value?.data || []
  busy.value = false
  render()
}
onMounted(load)
</script>

<style scoped>
.ranking { max-height:432px; scrollbar-width:thin }
.ranking th { position:sticky; top:0; z-index:1 }
.ranking td { padding:8px }
.ranking small { display:block; color:var(--muted) }
.delta { display:inline-block; padding:4px 8px; border-radius:6px; min-width:72px; text-align:center; font-weight:600 }
.delta.up { background:#fff0f2 }
.delta.down { background:#e5f8f1 }
.results { grid-template-columns:minmax(305px,1fr) minmax(0,2.2fr); align-items:start }
.ring { position:relative }
.ring .chart-box { height:205px }
.count { position:absolute; top:50%; left:50%; transform:translate(-50%,-50%); color:var(--muted); text-align:center; pointer-events:none }
.count strong { display:block; font-size:29px; color:var(--ink) }
.legend { display:flex; justify-content:center; gap:17px; flex-wrap:wrap }
.legend i { display:inline-block; width:8px; height:8px; margin-right:5px; border-radius:50% }
@media(max-width:900px) { .results { grid-template-columns:100% } }
</style>
