<template>
  <div>
    <!-- 三步引导表单 -->
    <el-card class="page-card pred-form" shadow="hover">
      <template #header>
        <span class="card-title">趋势预测</span>
        <span class="text-muted" style="margin-left: 8px">三步完成：选股票 → 选模型 → 点预测</span>
      </template>

      <div class="steps" v-if="!hasResult">
        <div class="step"><span class="step-num">1</span> 选择股票</div>
        <div class="step-arrow">→</div>
        <div class="step"><span class="step-num">2</span> 选择模型</div>
        <div class="step-arrow">→</div>
        <div class="step"><span class="step-num">3</span> 点击「开始预测」</div>
      </div>

      <el-form inline label-position="top" class="pred-fields">
        <el-form-item label="股票名称或代码">
          <el-select v-model="form.stock_code" filterable placeholder="如：贵州茅台" style="width: 100%">
            <el-option v-for="s in store.stocks" :key="s.stock_code"
                       :label="`${s.name}（${s.stock_code} · ${s.industry}）`" :value="s.stock_code" />
          </el-select>
        </el-form-item>
        <el-form-item label="预测模型">
          <el-select v-model="form.model_id" style="width: 100%">
            <el-option v-for="m in modelsForH(form.horizon)" :key="m.model_id"
                       :label="friendlyModel(m.model_id)" :value="m.model_id" />
          </el-select>
        </el-form-item>
        <el-form-item label="预测期">
          <el-radio-group v-model="form.horizon">
            <el-radio-button v-for="o in HORIZON_OPTS" :key="o.v" :value="o.v"
                             :disabled="!modelsForH(o.v).length">{{ o.t }}</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label=" ">
          <el-button type="primary" size="large" :loading="loading" :disabled="!modelsForH(form.horizon).length" @click="doPredict">
            {{ loading ? '模型推算中…' : '开始预测' }}
          </el-button>
        </el-form-item>
      </el-form>
      <div class="text-muted" v-if="!modelsForH(form.horizon).length">
        该预测期暂无上线模型（请在系统管理页上线对应模型，需管理员）
      </div>

      <div class="mode-bar">
        <el-switch v-model="replayMode" :disabled="!cal.length" active-text="历史回放" />
        <span class="text-muted">{{ replayMode ? '使用当前模型重算历史窗口，评估表现请查看逐折实验。' : '当前为实时预测：以最新交易日数据预测未来，要等未来交易日走完才能验证；想现在就看准不准，打开上面的开关选一个过去的日子' }}</span>
        <el-button v-if="!replayMode" text type="primary" :loading="batchLoading" :disabled="!form.model_id" @click="doBatch">全股票池一键预测 ↗</el-button>
      </div>
      <div v-if="replayMode" class="replay-row">
        <span class="text-muted" style="margin-right: 8px">基准日</span>
        <el-date-picker v-model="form.as_of" type="date" placeholder="选历史日期"
                        value-format="YYYY-MM-DD" :disabled-date="disabledReplayDate"
                        :clearable="false" style="width: 160px" />
        <el-button size="small" style="margin-left: 8px" :disabled="loading" @click="pickRandomDate">随机抽一天</el-button>
        <span class="text-muted" style="margin-left: 10px">
          {{ replayRangeText }} · 非交易日使用前一交易日
        </span>
      </div>
      <div v-if="replayMode && form.as_of && lastVerifiable && form.as_of > lastVerifiable" class="replay-warn">
        这个日期之后真实交易日不足 {{ form.horizon }} 日：可以预测，但要等数据更新后才能对比验证
      </div>
    </el-card>
    <div class="notice" v-if="failed" role="alert">本次预测未完成，请检查模型状态和交易日期后重试。</div>
    <div class="skeleton" v-else-if="loading" role="status">正在计算趋势与收益区间…</div>

    <!-- 预测结果 -->
    <template v-if="result">
      <el-row :gutter="16">
        <el-col :span="14">
          <el-card class="page-card result-hero" shadow="hover">
            <div class="trend-banner" :class="result.trend_pred">
              <div class="kpi-label">未来 {{ horizonText }} 预测结论</div>
              <div class="banner-main">{{ trendText(result.trend_pred) }}</div>
            </div>
            <div class="conclusion">{{ conclusion }}</div>
            <div class="prob-bar" aria-hidden="true">
              <div class="prob-seg up" :style="{ width: pct(result.prob_up) }">
                <span v-if="result.prob_up > 0.12">看涨 {{ pct(result.prob_up) }}</span>
              </div>
              <div class="prob-seg flat" :style="{ width: pct(result.prob_flat) }">
                <span v-if="result.prob_flat > 0.12">震荡 {{ pct(result.prob_flat) }}</span>
              </div>
              <div class="prob-seg down" :style="{ width: pct(result.prob_down) }">
                <span v-if="result.prob_down > 0.12">看跌 {{ pct(result.prob_down) }}</span>
              </div>
            </div>
            <div class="meta-row">
              <span>基于 <b>{{ friendlyModel(result.model_id) }}</b> ｜ 数据截至 <b>{{ result.as_of_date }}</b></span>
              <span>
                <el-tag v-if="!result.degraded && result.from_cache" size="small" type="info" effect="plain">缓存</el-tag>
                <el-tag v-else-if="!result.degraded" size="small" type="success" effect="plain">即时推理</el-tag>
                <el-tag v-if="result.degraded" size="small" type="warning" effect="plain">降级 · 历史结果</el-tag>
              </span>
            </div>
          </el-card>
        </el-col>
        <el-col :span="10">
          <el-card class="page-card advice-card" shadow="hover">
            <template #header><span class="card-title">参考建议</span></template>
            <div class="advice" :class="advice.level">
              <div class="advice-main">{{ advice.text }}</div>
              <div class="advice-sub">{{ advice.detail }}</div>
            </div>
            <div class="range">90% 预测区间 &nbsp; {{ percent(result.interval_low) }} 至 {{ percent(result.interval_high) }}</div>
            <div class="advice-note" v-if="inconsistent">
              模型信号不一致：趋势判断为「{{ trendText(result.trend_pred) }}」，但收益预估方向相反，说明把握不大
            </div>
            <div class="advice-risk">⚠ 仅用于学术研究，不构成投资建议</div>
            <div class="model-metrics" v-if="modelMetrics">
              <div class="kpi-label" style="margin-top: 8px">该模型样本外历史表现{{ modelMetrics.eval_period ? `（${modelMetrics.eval_period}）` : '' }}</div>
              <div class="metrics-row">
                <span>准确率 <b>{{ modelMetrics.accuracy }}</b></span>
                <span>Macro-F1 <b>{{ modelMetrics.macro_f1 }}</b></span>
              </div>
            </div>
          </el-card>
        </el-col>
      </el-row>

      <!-- 真实对比 -->
      <el-card class="page-card verify-cta" v-if="result && form.as_of" shadow="hover">
        <div class="verify-cta-row">
          <span class="card-title">预测准不准？</span>
          <el-button v-if="!showReal" type="success" size="large" :loading="realLoading" @click="showCompare">
            看真实走势对比验证 →
          </el-button>
          <el-button v-else type="warning" size="large" plain @click="hideCompare">隐藏对比</el-button>
        </div>
        <template v-if="showReal">
          <div v-if="verdict.state === 'none'" class="verify-summary text-muted">
            {{ result.as_of_date >= (cal[cal.length - 1] || '9999')
              ? `这是数据快照的最后一天（${result.as_of_date}），之后的行情还没发生，暂时无法对比验证`
              : '这一天之后没有这只股票的真实行情，无法对比' }}
          </div>
          <div v-else-if="verdict.state === 'pending'" class="verify-summary text-muted">
            基准日之后真实交易日尚不足 {{ result.horizon }} 日（已走 {{ realData.dates.length }} 日），暂不判定，等数据更新后再看
          </div>
          <div v-else-if="verdict.state === 'unknown'" class="verify-summary">有效历史数据不足，无法计算 60 日波动率，暂不判定。</div>
          <template v-else>
            <div class="verify-summary">{{ verifySummary }}</div>
            <el-row :gutter="16" style="margin-top: 8px">
              <el-col :span="6"><div class="verify-kpi"><div class="kpi-label">模型预测</div><div :class="['kpi-value', dirClass(predDir)]">{{ trendText(result.trend_pred) }}</div></div></el-col>
              <el-col :span="6"><div class="verify-kpi"><div class="kpi-label">真实结果</div><div :class="['kpi-value', dirClass(realDir)]">{{ realText }}</div><div class="verify-sub">{{ realNote }}</div></div></el-col>
              <el-col :span="6"><div class="verify-kpi"><div class="kpi-label">判定</div><div class="kpi-value" :class="verdict.state">{{ verdict.state === 'ok' ? '✓ 猜对了' : '✗ 猜错了' }}</div></div></el-col>
              <el-col :span="6"><div class="verify-kpi"><div class="kpi-label">幅度偏差</div><div class="kpi-value">{{ retDiff }}</div></div></el-col>
            </el-row>
          </template>
        </template>
      </el-card>
    </template>

    <!-- 走势主图（常驻单卡，避免双 ref 竞态） -->
    <el-card class="page-card" shadow="hover" v-show="!loading && hist.dates.length">
      <template #header>
        <span class="card-title">{{ currentStockName }} 走势与预测</span>
        <span class="text-muted" style="margin-left: 8px">
          黑线 = 基准日之前约一年的真实价格 ｜ <span style="color:#e67e22">橙色虚线+区间 = 模型预估的未来走势（中位 + 90% 区间）</span>
          <span v-if="showReal"> ｜ <span style="color:#16a085">青色线 = 之后真实发生的走势</span></span>
          <span v-if="result && !result.path?.length">本次结果无逐日预测路径</span>
        </span>
      </template>
      <el-row :gutter="16">
        <el-col :span="15">
          <div class="chart-cap kpi-label">
            近一年全景（黑线截至基准日 <b class="cap-date">{{ result?.as_of_date || '—' }}</b>；可拖动底部滑块缩放）
          </div>
          <div ref="histEl" class="chart-box tall"></div>
        </el-col>
        <el-col :span="9">
          <div class="chart-cap kpi-label">
            基准日 <b class="cap-date">{{ result?.as_of_date || '—' }}</b> 附近放大：之前 {{ insetDays }} 个交易日 + 预测段（重点看这里）
          </div>
          <div ref="zoomEl" class="chart-box tall"></div>
        </el-col>
      </el-row>
      <div class="text-muted" v-if="!hist.dates.length" style="margin-top: 4px">
        这个日期之前没有该股票的完整行情（上市不足约 60 个交易日），请换一个更晚的日期
      </div>
      <div class="text-muted" v-if="showReal && realData.dates.length" style="margin-top: 4px">
        对比口径：只比较基准日之后 {{ result?.horizon }} 个交易日，实际结果按过去 60 个有效交易日的波动率划分三类（图上带 * 的日期为尚未发生的预估工作日）
      </div>
    </el-card>

  </div>
</template>

<script setup>
import { reactive, ref, computed, onMounted, onBeforeUnmount, nextTick, watch } from 'vue'
import { useRoute } from 'vue-router'
import { actualTrend, percent, priceAt, stateBands } from '../lib/stocks'
import { latestRequest, finite } from '../lib/market'
import { ElMessage } from 'element-plus'
import api from '../api'
import { useAppStore } from '../stores/app'
import { useChart } from '../composables/useChart'

const store = useAppStore()
const query = useRoute().query
const stock = store.stockLabels[query.stock] ? query.stock : store.stockLabels['600519'] ? '600519' : store.stocks[0]?.stock_code
const initialH = [1,5,10].includes(+query.h) ? +query.h : 5
const form = reactive({ stock_code: stock, model_id: '', horizon: initialH, as_of: null })
const failed = ref(false)
const result = ref(null)
// 首次拿到结果前展示三步引导；之后的自动重预测不再把引导显示出来
const hasResult = ref(false)
const hist = reactive({ dates: [], closes: [], rets: [], states: [] })
const loading = ref(false)

const showReal = ref(false)
const realLoading = ref(false)
const realData = reactive({ dates: [], closes: [] })

const replayMode = ref(false)
watch(replayMode, (on) => {
  if (on) {
    if (!form.as_of) form.as_of = defaultReplayDate()
  } else {
    form.as_of = null
  }
})

// ---- 常量（须与后端口径一致）----
const DAY = 86400e3
const HIST_DAYS = 240        // 基准日之前展示的交易日数（约 1 年）
const VIEW_POINTS = 150      // 全景图默认视野内的点数（聚焦基准日附近）
const INSET_DAYS = 40       // 放大图展示的基准日之前交易日数
const REPLAY_START = '2015-01-05'   // walk-forward 样本外评估起点，更早的日期属于训练内样本
const HORIZON_OPTS = [{ v: 1, t: '明天' }, { v: 5, t: '未来 1 周' }, { v: 10, t: '未来 2 周' }]

const MODEL_NAMES = {
  lstm: 'LSTM 长短期记忆网络',
  cnn_lstm: 'CNN-LSTM 卷积形态增强',
  lstm_attn: 'LSTM + 注意力机制',
  transformer: 'Transformer 自注意力',
}
const ARCH_RANK = { lstm: 0, cnn_lstm: 1, transformer: 2, lstm_attn: 3 }
const modelRank = (id) => {
  // 长名优先匹配，避免 lstm 抢先匹配 lstm_attn
  const arch = Object.keys(ARCH_RANK).sort((x, y) => y.length - x.length).find((k) => id.startsWith(k))
  return arch ? ARCH_RANK[arch] : 9
}
const friendlyModel = (id) => {
  const key = Object.keys(MODEL_NAMES).sort((a,b) => b.length - a.length).find((k) => id.startsWith(k))
  return (key ? MODEL_NAMES[key] : id) + `（${id}）`
}
const trendText = (t) => ({ UP: '上涨', DOWN: '下跌', FLAT: '震荡' }[t] || t)
const pct = (v) => (v * 100).toFixed(0) + '%'
const horizonText = computed(() => ({ 1: '1 个交易日', 5: '5 个交易日（约 1 周）', 10: '10 个交易日（约 2 周）' }[result.value?.horizon || form.horizon]))

// ---- 交易日历（HS300 指数日期；用于约束回放日期与预估未来工作日）----
const cal = ref([])
const calSet = computed(() => new Set(cal.value))
const fmtDate = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const addDays = (s, n) => new Date(Date.parse(s) + n * DAY).toISOString().slice(0, 10)
const lastVerifiable = computed(() => cal.value[cal.value.length - 1 - form.horizon] || '')
const replayRangeText = computed(() => `${REPLAY_START.slice(0, 7)} ~ ${cal.value[cal.value.length - 1] || '—'}`)
const currentStock = computed(() => store.stocks.find((x) => x.stock_code === form.stock_code))
const currentStockName = computed(() => (currentStock.value ? `${currentStock.value.name}（${form.stock_code}）` : form.stock_code))

function defaultReplayDate() {
  // 数据末尾往前约 3 个月：走势新鲜且之后有足够的真实交易日可对比
  const i = cal.value.length - 1 - form.horizon - 60
  return cal.value[Math.max(0, i)] || null
}

// 只设硬边界：样本外起点之前、数据末尾之后、上市不足预热期。非交易日不在这里禁用——
// 允许选择后在预测时自动顺延到前一个交易日（静默拒绝会让用户以为"换了日期没反应"）
function disabledReplayDate(d) {
  const s = fmtDate(d)
  const last = cal.value[cal.value.length - 1]
  if (s < REPLAY_START || (last && s > last)) return true
  const ld = currentStock.value?.list_date
  if (ld && s < addDays(ld, 100)) return true   // 特征需要约 60 个交易日预热
  return false
}

function snapToTradingDay(s) {
  for (let i = 0; i < 15 && s; i++) {
    if (calSet.value.has(s)) return s
    s = addDays(s, -1)
  }
  return null
}

function pickRandomDate() {
  const dates = cal.value.filter(day => day !== form.as_of && day <= lastVerifiable.value && !disabledReplayDate(new Date(day + 'T12:00:00')))
  if (!dates.length) return ElMessage.info('暂无可供完整回放的交易日')
  form.as_of = dates[Math.floor(Math.random() * dates.length)]
}

// ---- 模型：按预测期过滤（每个模型只训练了一个 horizon）----
const modelsForH = (h) => {
  const re = new RegExp(`_h${h}(_|$)`)
  // 同一预测期内优先选短窗口训练的版本（_w…，较新的训练协议）
  return store.activeModels.filter((m) => re.test(m.model_id))
    .sort((a, b) => /_w/.test(b.model_id) - /_w/.test(a.model_id) || modelRank(a.model_id) - modelRank(b.model_id))
}
watch(() => form.horizon, () => {
  if (!modelsForH(form.horizon).some((m) => m.model_id === form.model_id)) {
    form.model_id = modelsForH(form.horizon)[0]?.model_id || ''
  }
})

const modelMetrics = computed(() => {
  const m = store.models.find((x) => x.model_id === form.model_id)
  if (!m?.metrics_summary) return null
  try {
    const o = JSON.parse(m.metrics_summary)
    if (o.accuracy == null) return null   // 终模型行若没有样本外指标则不展示（避免显示 undefined）
    const num = (v) => (typeof v === 'number' ? v.toFixed(3) : v)
    return { accuracy: typeof o.accuracy === 'number' ? (o.accuracy * 100).toFixed(1) + '%' : o.accuracy,
             macro_f1: num(o.macro_f1) ?? '—', eval_period: o.eval_period || '' }
  } catch { return null }
})

// ---- 结论与建议 ----
const conclusion = computed(() => {
  const r = result.value
  if (!r) return ''
  const ret = percent(r.ret_pred)
  const band = `预估区间 ${percent(r.interval_low)} ~ ${percent(r.interval_high)}`
  if (r.trend_pred === 'UP') return `模型预计${horizonText.value}上涨约 ${ret}（${band}）`
  if (r.trend_pred === 'DOWN') return `模型预计${horizonText.value}下跌约 ${ret}（${band}）`
  return `模型预计${horizonText.value}以震荡为主（预期收益 ${ret}，${band}）`
})

// 趋势分类头与收益路径头各自独立输出：方向相反时不能当成有把握的结论展示
const inconsistent = computed(() => {
  const r = result.value
  if (!r) return false
  return (r.trend_pred === 'UP' && r.ret_pred < 0) || (r.trend_pred === 'DOWN' && r.ret_pred > 0)
})

const advice = computed(() => {
  const r = result.value
  if (!r) return { level: '', text: '', detail: '' }
  if (inconsistent.value) {
    return { level: 'hold', text: '信号不一致 · 建议观望', detail: '趋势判断与收益预估方向相反，模型把握不大' }
  }
  const conf = Math.max(r.prob_up, r.prob_flat, r.prob_down)
  const prob = (v) => (v * 100).toFixed(1) + '%'
  if (r.trend_pred === 'UP') {
    return {
      level: conf >= 0.5 ? 'strong-buy' : 'buy',
      text: conf >= 0.5 ? '看涨 · 积极关注' : '看涨 · 适度关注',
      detail: `上涨概率 ${prob(r.prob_up)}，预期收益 ${percent(r.ret_pred)}`,
    }
  }
  if (r.trend_pred === 'DOWN') {
    return {
      level: conf >= 0.5 ? 'strong-sell' : 'sell',
      text: conf >= 0.5 ? '看跌 · 风险警示' : '看跌 · 注意风险',
      detail: `下跌概率 ${prob(r.prob_down)}，预期收益 ${percent(r.ret_pred)}`,
    }
  }
  return { level: 'hold', text: '震荡 · 持有观望', detail: `方向不明确（概率 ${prob(r.prob_flat)}），建议观望` }
})

// ---- 对比判定 ----
// σ60：基准日及之前 60 个有效交易日的日对数收益标准差（ddof=1，与特征构造一致）
const sigma60 = computed(() => {
  const i = hist.dates.indexOf(result.value?.as_of_date)
  if (i < 59) return null
  const rs = hist.rets.slice(i - 59, i + 1)
  if (!rs.every(finite)) return null
  const m = rs.reduce((a, b) => a + b, 0) / rs.length
  return Math.sqrt(rs.reduce((a, b) => a + (b - m) ** 2, 0) / (rs.length - 1))
})
const baseClose = computed(() => {
  const i = hist.dates.indexOf(result.value?.as_of_date)
  return i >= 0 ? hist.closes[i] : null
})
const realComplete = computed(() => result.value != null && realData.dates.length >= result.value.horizon)
const realRet = computed(() => {
  if (!realData.dates.length || baseClose.value == null || !result.value) return null
  const h = result.value.horizon
  if (realData.dates.length < h) return null   // 只按完整的 h 日窗口判定，不用不足窗口的末端
  return Math.log(realData.closes[h - 1] / baseClose.value)
})
// 实际结果按 60 日波动率和预测期分成三类，与训练标签同口径
const realized = computed(() => actualTrend(realRet.value, sigma60.value, result.value?.horizon))
const direction = t => ({ UP:1, DOWN:-1, FLAT:0 })[t] ?? 0
const predDir = computed(() => direction(result.value?.trend_pred))
const realDir = computed(() => direction(realized.value))
const verdict = computed(() => {
  if (!result.value || !showReal.value || !realData.dates.length) return { state:'none' }
  if (!realComplete.value) return { state:'pending' }
  if (!realized.value) return { state:'unknown' }
  return { state:realized.value === result.value.trend_pred ? 'ok' : 'miss' }
})
const realText = computed(() => (realized.value ? trendText(realized.value) : '—'))
const realNote = computed(() => (realRet.value == null ? '' : '对数收益 ' + percent(realRet.value)))
const verifySummary = computed(() => {
  const r = result.value
  if (!r || !['ok', 'miss'].includes(verdict.value.state)) return ''
  return `模型预测 ${trendText(r.trend_pred)}（${percent(r.ret_pred)}），${r.horizon} 个交易日走完后实际${realText.value}（${realNote.value}） → ${verdict.value.state === 'ok' ? '猜对了' : '猜错了'}`
})
const retDiff = computed(() => {
  if (realRet.value == null || !result.value) return '—'
  const diff = (realRet.value - result.value.ret_pred) * 100
  return `${diff > 0 ? '+' : ''}${diff.toFixed(2)} 个百分点`
})
const dirClass = (d) => (d > 0 ? 'up' : d < 0 ? 'down' : '')

// ---- 走势图：历史、预测、之后真实共用同一条时间轴 ----
// 全景图看趋势背景；放大图看基准日附近的逐日对比（预测段只有 h 个点，在全景里太窄）
const insetDays = ref(Math.min(INSET_DAYS, HIST_DAYS))

function futureSlots(h) {
  // 未来第 k 个交易日的标签：已发生用真实日期，未发生按工作日预估并加 *
  const out = []
  let prev = hist.dates[hist.dates.length - 1]
  if (!prev) return new Array(h).fill('+')
  for (let k = 0; k < h; k++) {
    const real = realData.dates[k]
    if (real) { out.push(real.slice(5)); prev = real; continue }
    do { prev = addDays(prev, 1) } while ([0, 6].includes(new Date(prev).getUTCDay()))
    out.push(prev.slice(5) + '*')
  }
  return out
}

const tooltipFmt = (ps) => {
  const keep = ps.filter((p) => ['真实价格', '预测走势', '之后真实走势'].includes(p.seriesName))
  if (!keep.length) return ''
  return [keep[0].axisValue, ...keep.map((p) => `${p.marker}${p.seriesName}：${(Array.isArray(p.value) ? p.value[1] : p.value) ?? '—'}`)].join('<br/>')
}

function buildOption(fromIdx, zoomable) {
  const dates = hist.dates.slice(fromIdx)
  const closes = hist.closes.slice(fromIdx)
  const N = dates.length
  const r = result.value
  const h = r?.horizon || form.horizon
  const xLabels = dates.map((d) => (zoomable ? d : d.slice(5)))   // 放大图只显示月-日
  const baseIdx = r ? dates.indexOf(r.as_of_date) : -1
  const showForecast = baseIdx === N - 1 && baseIdx >= 0   // 预测线只从基准日（历史末端）延伸
  const pad = new Array(Math.max(N - 1, 0)).fill(null)

  const markAreas = stateBands(xLabels, hist.states.slice(fromIdx))
  const series = [{
    name: '真实价格', type: 'line', data: [...closes, ...new Array(h).fill(null)],
    showSymbol: false, itemStyle: { color: '#2c3e50' }, lineStyle: { width: 1.8 },
    markArea: { silent: true, data: markAreas },
  }]
  if (r && r.path && r.path.length && showForecast) {
    const base = closes[baseIdx]
    const mid = [], low = [], high = []
    r.path.forEach((p) => {
      mid.push(priceAt(base, p.ret_pred))
      low.push(priceAt(base, p.interval_low))
      high.push(priceAt(base, p.interval_high))
    })
    // 三条线都从基准日收盘价出发，与历史线首尾相接
    const markLine = {
      silent: true, symbol: 'none',
      data: [{ xAxis: xLabels[baseIdx], lineStyle: { color: '#e67e22', type: 'dashed', width: 1.5 },
               label: { formatter: `预测起点 ${r.as_of_date.slice(5)}` } }],
    }
    series.push({
      name: '预测走势', type: 'line', data: [...pad, base, ...mid],
      lineStyle: { type: 'dashed', width: 2.5, color: '#e67e22' },
      itemStyle: { color: '#e67e22' }, symbol: 'circle', symbolSize: 7, z: 4, markLine,
    })
    series.push({
      name: '预测区间下沿', type: 'line', stack: 'band', data: [...pad, base, ...low],
      lineStyle: { opacity: 0 }, symbol: 'none', silent: true, tooltip: { show: false },
    })
    series.push({
      name: '预测区间', type: 'line', stack: 'band', data: [...pad, 0, ...high.map((v, i) => +(v - low[i]).toFixed(2))],
      lineStyle: { opacity: 0 }, symbol: 'none', silent: true, tooltip: { show: false },
      itemStyle: { color: '#efb77c' }, areaStyle: { color: 'rgba(230,126,34,0.16)' },
    })
  }
  if (showReal.value && showForecast) {
    series.push({
      name: '之后真实走势', type: 'line', data: [...pad, closes[baseIdx], ...realData.closes.slice(0, h)],
      showSymbol: true, symbolSize: 6, lineStyle: { width: 2.5, color: '#16a085' },
      itemStyle: { color: '#16a085' }, z: 5,
    })
  }

  const option = {
    grid: zoomable ? { left: 64, right: 30, top: 50, bottom: 64 } : { left: 12, right: 20, top: 30, bottom: 14, containLabel: true },
    tooltip: { trigger: 'axis', formatter: tooltipFmt },
    xAxis: { type: 'category', data: [...xLabels, ...futureSlots(h)], boundaryGap: false,
      axisLabel: { rotate: 30, fontSize: zoomable ? 10 : 11 } },
    yAxis: { type: 'value', scale: true,
      splitLine: { lineStyle: { color: '#ecf0f1' } }, axisLabel: { fontSize: 11 } },
    series,
  }
  if (zoomable) {
    const zoomStart = Math.max(0, (1 - VIEW_POINTS / (N + h)) * 100)
    option.legend = { type: 'scroll', top: 6, textStyle: { fontSize: 11 }, data: series.map(s => s.name).filter(n => n !== '预测区间下沿') }
    option.dataZoom = [
      { type: 'inside', start: zoomStart, end: 100 },
      { type: 'slider', start: zoomStart, end: 100, height: 18, bottom: 10 },
    ]
  } else {
    option.dataZoom = [{ type: 'inside', start: 0, end: 100 }]
    // 图内直接标出基准日（换日期时最直观的"变了"的线索）
    if (r) {
      option.graphic = [{ type: 'text', left: 24, top: 6, silent: true,   // 放左上角，避开右侧的"预测起点"标注
        style: { text: `基准日 ${r.as_of_date}`, fill: '#e67e22', font: 'bold 15px sans-serif' } }]
    }
  }
  return option
}

const { el: histEl, render: renderHist } = useChart(() => buildOption(0, true))
const { el: zoomEl, render: renderZoom } = useChart(() => buildOption(Math.max(0, hist.dates.length - insetDays.value), false))
async function renderCharts() {
  await nextTick()
  renderHist()
  renderZoom()
  // 更新反馈：放大图固定以基准日为右端，换日期时"预测起点"竖线的横向位置不变，
  // 容易被误认为"图没更新"——每次重画都让两张图闪一下橙色描边
  for (const el of [histEl.value, zoomEl.value]) {
    if (!el) continue
    el.classList.remove('just-updated')
    void el.offsetWidth   // 强制重排，确保动画每次都重新播放
    el.classList.add('just-updated')
  }
}

// 一次性提交预测及其历史窗口，迟到的第二次请求也不能改写当前图。
const start = latestRequest()
let isActive = () => false
let autoTimer

async function historyFor(code, end) {
  const { data } = await api.stockDaily(code, addDays(end, -420), end)
  const rows = (data || []).filter(r => r.close > 0).slice(-HIST_DAYS)
  const dates = rows.map(r => String(r.trade_date).slice(0, 10))
  return {
    dates, closes:rows.map(r => Number(r.close)),
    rets:rows.map(r => finite(r.log_return) ? Number(r.log_return) : null),
    states:dates.map(d => indexStates.get(d)),
  }
}

function reset() {
  clearTimeout(autoTimer)
  start()
  loading.value = realLoading.value = showReal.value = failed.value = false
  result.value = null
  Object.assign(realData, { dates:[], closes:[] })
  Object.assign(hist, { dates:[], closes:[], rets:[], states:[] })
}

async function doPredict() {
  reset()
  const { stock_code, model_id, horizon } = form
  if (!stock_code || !model_id) return
  const as_of = replayMode.value ? snapToTradingDay(form.as_of) : undefined
  if (replayMode.value && (!as_of || as_of < REPLAY_START)) {
    failed.value = true
    return
  }
  const current = start()
  isActive = current
  loading.value = true
  try {
    const { data } = await api.predict({ stock_code, model_id, horizon, as_of })
    if (!current()) return
    const window = await historyFor(stock_code, data.as_of_date)
    if (!current()) return
    Object.assign(hist, window)
    result.value = data
    hasResult.value = true
    if (as_of && data.as_of_date !== form.as_of) ElMessage.info('已按最近有效交易日 ' + data.as_of_date + ' 预测')
    if (!as_of) api.dashboard().then(r => { if (current()) store.overview = r.data }).catch(() => {})
  } catch {
    if (current()) failed.value = true
  } finally {
    if (current()) {
      loading.value = false
      await renderCharts()
    }
  }
}

async function showCompare() {
  if (!result.value || realLoading.value) return
  const current = isActive
  const { as_of_date, horizon } = result.value
  realLoading.value = true
  try {
    const resp = await api.stockDaily(form.stock_code, as_of_date, store.dataMeta?.max_date)
    if (!current()) return
    const rows = resp.data.filter(r => r.close > 0 && r.trade_date > as_of_date).slice(0, horizon)
    realData.dates = rows.map(r => String(r.trade_date).slice(0, 10))
    realData.closes = rows.map(r => Number(r.close))
    showReal.value = true
    renderCharts()
  } catch {
    if (current()) showReal.value = false
  } finally {
    if (current()) realLoading.value = false
  }
}

function hideCompare() {
  showReal.value = false
  renderCharts()
}

const batchLoading = ref(false)
async function doBatch() {
  if (!form.model_id) return ElMessage.warning('请先选择模型')
  batchLoading.value = true
  try {
    const resp = await api.predictBatch({ model_id: form.model_id, horizon: form.horizon })
    const ok = (resp.data || []).filter((x) => !x.error).length
    store.overview = (await api.dashboard()).data
    ElMessage.success(`批量预测完成：${ok} 只成功，可前往仪表盘看汇总`)
  } catch {
    // API 拦截器已展示错误。
  } finally {
    batchLoading.value = false
  }
}

const indexStates = new Map()
watch(form, () => {
  reset()
  if (form.model_id) {
    loading.value = true
    autoTimer = setTimeout(doPredict, 200)
  }
})
onBeforeUnmount(reset)
onMounted(async () => {
  if (![1,5,10].some(h => modelsForH(h).length)) return
  if (!modelsForH(form.horizon).length) form.horizon = [1,5,10].find(h => modelsForH(h).length)
  const options = modelsForH(form.horizon)
  form.model_id = options.find(m => m.model_id === query.model)?.model_id || options[0].model_id
  try {
    const { data } = await api.indexDaily('2014-12-01')
    for (const r of data) indexStates.set(String(r.trade_date).slice(0, 10), r.market_state)
    cal.value = [...indexStates.keys()]
    if (hist.dates.length) {
      hist.states = hist.dates.map(d => indexStates.get(d))
      renderCharts()
    }
  } catch {
    ElMessage.warning('交易日历不可用，历史回放暂时关闭')
  }
})
</script>

<style scoped>
.steps { display: flex; align-items: center; gap: 10px; margin-bottom: 14px; flex-wrap: wrap; }
.step { display: flex; align-items: center; gap: 6px; font-size: 13px; color: #57606f; background: var(--tint); padding: 6px 12px; border-radius: 16px; }
.step-num { display: inline-flex; width: 20px; height: 20px; border-radius: 50%; background: var(--accent); color: #fff; align-items: center; justify-content: center; font-size: 12px; font-weight: 700; }
.step-arrow { color: #bdc3c7; }
.pred-fields { display:grid; grid-template-columns:minmax(185px,1fr) minmax(210px,1.15fr) auto auto; align-items:end; gap:14px }
.pred-fields :deep(.el-form-item) { min-width:0; margin:0 0 16px }
.pred-fields :deep(.el-form-item__label) { font-size:13px; color:var(--muted) }
.pred-fields :deep(.el-form-item__content) { min-width:0 }
.pred-fields :deep(.el-button) { height:32px }
.mode-bar, .replay-row, .meta-row { display:flex; align-items:center; flex-wrap:wrap; gap:10px }
.mode-bar { border-top:1px solid var(--border); padding-top:12px }
.mode-bar .el-button { margin-left:auto }
.replay-row { margin-top:10px }
.trend-banner { border-radius: 10px; padding: 20px; text-align: center; color: #fff; }
.trend-banner.UP { background: linear-gradient(135deg, #c0392b, #e74c3c); box-shadow: 0 4px 14px rgba(192,57,43,0.35); }
.trend-banner.DOWN { background: linear-gradient(135deg, #16a085, #1abc9c); box-shadow: 0 4px 14px rgba(22,160,133,0.35); }
.trend-banner.FLAT { background: linear-gradient(135deg, #7f8c8d, #95a5a6); box-shadow: 0 4px 14px rgba(127,140,141,0.35); }
.banner-main { font-size: 30px; font-weight: 700; margin-top: 4px; }
.conclusion { margin: 12px 4px; font-size: 15px; color: var(--ink); font-weight: 600; line-height: 1.6; }
.prob-bar { display: flex; height: 34px; border-radius: 8px; overflow: hidden; margin: 8px 4px 10px; font-size: 12px; color: #fff; font-weight: 700; }
.prob-seg { display: flex; align-items: center; justify-content: center; transition: width .5s; min-width: 0; color: #fff; }
.prob-seg.up { background: linear-gradient(90deg, #c0392b, #e74c3c); }
.prob-seg.flat { background: #95a5a6; }
.prob-seg.down { background: linear-gradient(90deg, #16a085, #1abc9c); }
.meta-row { margin-top:10px; font-size:13px; color:var(--muted); justify-content:space-between }
.advice { border-radius: 8px; padding: 14px 16px; }
.advice-main { font-size: 19px; font-weight: 700; }
.advice-sub { font-size: 12px; margin-top: 4px; color: #606266; }
.advice.strong-buy { background: rgba(231,76,60,0.12); border-left: 4px solid #c0392b; }
.advice.strong-buy .advice-main { color: #c0392b; }
.advice.buy { background: rgba(231,76,60,0.06); border-left: 4px solid #e74c3c; }
.advice.buy .advice-main { color: #e74c3c; }
.advice.strong-sell { background: rgba(22,160,133,0.12); border-left: 4px solid #149174; }
.advice.strong-sell .advice-main { color: #16a085; }
.advice.sell { background: rgba(22,160,133,0.06); border-left: 4px solid #1abc9c; }
.advice.sell .advice-main { color: #1abc9c; }
.advice.hold { background: rgba(149,165,166,0.12); border-left: 4px solid #7f8c8d; }
.advice.hold .advice-main { color: #57606f; }
.advice-note { margin-top: 10px; padding: 8px 12px; border-radius: 6px; font-size: 13px; line-height: 1.6; color: #8a5a00; background: rgba(243,156,18,0.12); border-left: 3px solid #f39c12; }
.advice-risk { margin-top: 10px; font-size: 12px; color: #b88230; }
.range { font-size:13px; padding:6px 0 10px }
@media(max-width:1140px){ .pred-fields { grid-template-columns:repeat(2,minmax(0,1fr)) } }
@media(max-width:700px){ .pred-fields { grid-template-columns:100%; gap:0 } .verify-cta-row { flex-wrap:wrap; gap:10px } }
.metrics-row { display: flex; gap: 18px; font-size: 13px; color: #606266; }
.metrics-row b { color: var(--ink); }

.verify-cta :deep(.el-card__body) { padding-top: 14px; }
.verify-cta-row { display: flex; align-items: center; justify-content: space-between; }
.verify-summary { font-size: 14px; color: var(--ink); margin: 10px 0 2px; font-weight: 600; }
.verify-kpi { padding: 6px 12px; }
.verify-sub { font-size: 12px; color: #8a94a6; line-height: 1.5; }
.chart-cap { margin: 2px 0 4px; }
.cap-date { color: #e67e22; font-size: 14px; }
.just-updated { animation: chartFlash .7s ease-out; }
@keyframes chartFlash {
  0% { box-shadow: inset 0 0 0 3px rgba(230,126,34,0.6); border-radius: 6px; }
  100% { box-shadow: inset 0 0 0 3px rgba(230,126,34,0); border-radius: 6px; }
}
.replay-warn { margin-top: 6px; padding: 6px 12px; border-radius: 6px; font-size: 13px; color: #8a5a00; background: rgba(243,156,18,0.12); border-left: 3px solid #f39c12; }
.kpi-value.ok { color: #16a085; }
.kpi-value.miss { color: #c0392b; }
</style>
