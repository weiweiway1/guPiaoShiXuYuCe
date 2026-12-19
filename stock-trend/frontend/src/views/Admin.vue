<template>
  <div>
    <el-card class="page-card" header="数据更新链（回补 → 趋势分析重算 → 推理重载 → 缓存清理）">
      <el-button type="primary" :loading="updating" @click="doUpdate">手动触发增量更新</el-button>
      <div class="text-muted" style="margin-top: 8px">
        启用定时更新后，每个工作日 17:00 执行。结果见任务日志。
      </div>
      <el-alert v-if="updateMsg" :title="updateMsg" :closable="false" style="margin-top: 8px" />
    </el-card>

    <el-card class="page-card" header="模型上下线（联动推理服务异步热加载）">
      <el-table :data="models" size="small">
        <el-table-column prop="model_id" label="模型 ID" width="160" />
        <el-table-column prop="model_type" label="类型" width="140" />
        <el-table-column prop="feature_version" label="特征版本" width="90" />
        <el-table-column label="Accuracy" width="100">
          <template #default="{ row }">{{ accOf(row) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 'ACTIVE' ? 'success' : 'info'" size="small">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="220">
          <template #default="{ row }">
            <el-button size="small" :type="row.status === 'ACTIVE' ? 'warning' : 'success'" plain
                       :disabled="changing" @click="toggle(row)">
              {{ row.status === 'ACTIVE' ? '下线' : '上线' }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-card class="page-card" header="任务日志">
      <el-table :data="tasks" size="small">
        <el-table-column prop="id" label="id" width="70" />
        <el-table-column prop="task_type" label="类型" width="110" />
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="taskTag(row.status)" size="small">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="started_at" label="开始" width="170" />
        <el-table-column prop="finished_at" label="结束" width="170" />
        <el-table-column prop="error_msg" label="信息" show-overflow-tooltip />
        <el-table-column prop="trigger_by" label="触发" width="130" />
      </el-table>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { ElMessage } from 'element-plus'
import api from '../api'
import { useAppStore } from '../stores/app'

const store = useAppStore()
const timers = new Set()
function refreshAfter(delay) {
  const timer = setTimeout(() => { timers.delete(timer); loadTasks() }, delay)
  timers.add(timer)
}
onBeforeUnmount(() => timers.forEach(clearTimeout))

const models = ref(store.models)
const tasks = ref([])
const updating = ref(false)
const changing = ref(false)
const updateMsg = ref('')

const taskTag = (s) => ({ SUCCESS: 'success', PARTIAL: 'warning', FAILED: 'danger', RUNNING: 'primary' }[s] || 'info')
const accOf = (row) => {
  try { return JSON.parse(row.metrics_summary || '{}').accuracy ?? '—' } catch { return '—' }
}

async function doUpdate() {
  updating.value = true
  try {
    const resp = await api.dataUpdate()
    updateMsg.value = resp.data?.message || resp.message || '已提交后台执行'
    ElMessage.success('更新链已提交后台执行，稍后刷新任务日志查看进度')
    refreshAfter(3000)
  } catch {
    updateMsg.value = "任务未提交，请检查服务连接"
  } finally {
    updating.value = false
  }
}

async function toggle(row) {
  if (changing.value) return
  changing.value = true
  const action = row.status === 'ACTIVE' ? 'deactivate' : 'activate'
  try {
    await api[action === 'activate' ? 'modelActivate' : 'modelDeactivate'](row.model_id)
    ElMessage.success(`${row.model_id} 已${action === 'activate' ? '上线' : '下线'}，推理服务热加载后台执行中`)
    await loadModels()
  } catch { /* 拦截器已提示 */ } finally {
    changing.value = false
  }
}

async function loadModels() {
  try {
    const resp = await api.models()
    store.models = models.value = resp.data || []
  } catch { /* noop */ }
}
async function loadTasks() {
  try {
    const resp = await api.tasks(30)
    tasks.value = resp.data || []
  } catch { /* noop */ }
}

onMounted(loadTasks)
</script>
