<template>
  <div>
    <el-card class="page-card" header="滚动验证实验">
      <el-table :data="experiments" size="small" highlight-current-row @current-change="selectExp">
        <el-table-column prop="exp_id" label="exp#" width="70" />
        <el-table-column prop="model_id" label="模型" width="140" />
        <el-table-column prop="model_type" label="类型" width="120" />
        <el-table-column label="Accuracy" width="100">
          <template #default="{ row }">{{ fmtMetric(row, 'accuracy') }}</template>
        </el-table-column>
        <el-table-column label="Macro-F1" width="100">
          <template #default="{ row }">{{ fmtMetric(row, 'macro_f1') }}</template>
        </el-table-column>
        <el-table-column label="参照：随机/多数类" width="150">
          <template #default="{ row }">{{ fmtRef(row) }}</template>
        </el-table-column>
        <el-table-column prop="seed" label="seed" width="70" />
        <el-table-column prop="created_at" label="时间" />
      </el-table>
      <div class="text-muted">点击行查看该实验分类指标明细与 DM 显著性</div>
    </el-card>

    <el-row :gutter="16" v-if="selected">
      <el-col :span="14">
        <el-card class="page-card" :header="`分类指标：${selected.model_id}`">
          <el-table :data="metricRows" size="small">
            <el-table-column prop="slice" label="切片" width="110" />
            <el-table-column prop="n" label="n" width="80" />
            <el-table-column prop="accuracy" label="Accuracy" width="100" />
            <el-table-column prop="macro_f1" label="Macro-F1" width="100" />
            <el-table-column prop="up_recall" label="UP 查全" width="90" />
            <el-table-column prop="flat_recall" label="FLAT 查全" width="100" />
            <el-table-column prop="down_recall" label="DOWN 查全" width="100" />
          </el-table>
          <div class="text-muted" style="margin-top: 6px">
            参照系：随机 33.3% / 多数类（FLAT）≈ 44%——Macro-F1 惩罚"全预测震荡"退化解
          </div>
        </el-card>
      </el-col>
      <el-col :span="10">
        <el-card class="page-card" header="模型两两 DM 检验（0-1 损失，p<0.05 显著）">
          <el-table :data="dmRows" size="small" v-if="dmRows.length">
            <el-table-column prop="pair" label="对比" />
            <el-table-column prop="m1" label="m1 胜次" width="90" />
            <el-table-column prop="m2" label="m2 胜次" width="90" />
            <el-table-column prop="sig" label="m2 显著胜" width="95" />
          </el-table>
          <el-empty v-else description="该实验无 DM 矩阵" :image-size="60" />
          <div class="text-muted">切片 = 32 股 × 3 horizon；Newey-West(h−1) + Harvey 调整</div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { reactive, ref, onMounted } from 'vue'
import api from '../api'
import { latestRequest } from '../lib/market'
const start = latestRequest()

const experiments = ref([])
const selected = ref(null)
const detail = ref(null)
const dmRows = ref([])

function parseMetrics(row) {
  try { return JSON.parse(row.metrics_json) } catch { return null }
}
function fmtMetric(row, key) {
  const m = parseMetrics(row)
  return m?.overall?.[key] != null ? m.overall[key] : '—'
}
function fmtRef(row) {
  const m = parseMetrics(row)
  const ref = m?.overall?.reference
  if (!ref) return '—'
  return `${ref.random_acc} / ${ref.majority_acc}`
}

const metricRows = ref([])
function buildMetricRows() {
  const m = detail.value
  if (!m) return
  const rows = []
  const push = (slice, o) => rows.push({
    slice, n: o?.n, accuracy: o?.accuracy, macro_f1: o?.macro_f1,
    up_recall: o?.per_class?.UP?.recall, flat_recall: o?.per_class?.FLAT?.recall,
    down_recall: o?.per_class?.DOWN?.recall,
  })
  for (const [h, values] of Object.entries(m.by_horizon || {})) push(h + ' 个交易日', values)
  if (!rows.length || rows.length > 1) push('总体', m.overall)
  metricRows.value = rows
}

async function selectExp(row) {
  if (!row) return
  const current = start()
  selected.value = row
  dmRows.value = []
  metricRows.value = []
  const [resp, dm] = await Promise.all([
    api.experiment(row.exp_id).catch(() => null), api.dmMatrix(row.exp_id).catch(() => null),
  ])
  if (!current()) return
  detail.value = resp?.data?.metrics
  buildMetricRows()
  dmRows.value = Object.entries(dm?.data?.dm?.summary || {}).map(([pair, v]) => ({
    pair:pair.replace(/_vs_/g, ' vs '), m1:v.m1_win_count, m2:v.m2_win_count, sig:v.m2_significant_wins,
  }))
}

onMounted(async () => {
  try {
    const resp = await api.experiments()
    experiments.value = resp.data || []
    if (experiments.value.length) selectExp(experiments.value[0])
  } catch { /* 拦截器已提示 */ }
})
</script>
