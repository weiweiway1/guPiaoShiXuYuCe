import { clearSession } from '../lib/session'
import axios from 'axios'
import { ElMessage } from 'element-plus'

const http = axios.create({ baseURL: '/api', timeout: 15000 })

// 请求拦截：附带 JWT
http.interceptors.request.use((config) => {
  const token = localStorage.getItem('token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

let redirecting = false

http.interceptors.response.use(
  response => {
    const body = response.data
    if (body?.code === 0) return body
    const error = new Error(body?.message || '接口返回异常，请稍后重试')
    ElMessage.error({ message: error.message, grouping: true })
    return Promise.reject(error)
  },
  error => {
    if (axios.isCancel(error)) return Promise.reject(error)
    if (error.response?.status === 401 && location.pathname !== '/login') {
      if (!redirecting) {
        redirecting = true
        clearSession()
        location.replace('/login?redirect=' + encodeURIComponent(location.pathname + location.search))
      }
    } else {
      const message = error.response?.data?.message ||
        (error.code === 'ECONNABORTED' ? '请求超时，请重试' : '请求失败，请检查服务连接')
      ElMessage.error({ message, grouping: true })
    }
    return Promise.reject(error)
  },
)

export default {
  // 鉴权
  login: (payload) => http.post('/auth/login', payload),
  register: (payload) => http.post('/auth/register', payload),
  // 股票与行情
  stocks: () => http.get('/stocks'),
  stockDaily: (code, from, to) => http.get('/stocks/daily', { params: { stock_code: code, from, to } }),
  indexDaily: (from) => http.get('/index/daily', { params: { from } }),
  trendAnalysis: (code, from, to) => http.get('/trend/analysis', { params: { stock_code: code, from, to } }),
  trendState: (days = 250) => http.get('/trend/state', { params: { days } }),
  correlation: (window = 60) => http.get('/analysis/correlation', { params: { window } }),
  momentum: (days = 120) => http.get('/analysis/momentum', { params: { days } }),
  volumePrice: (days = 60) => http.get('/analysis/volume-price', { params: { days } }),
  dashboard: () => http.get('/dashboard'),
  ranking: () => http.get('/ranking'),
  // 模型与预测
  models: () => http.get('/models'),
  predict: (payload) => http.post('/predict', payload),
  predictBatch: (payload) => http.post('/predict/batch', payload, { timeout: 300000 }),
  // 实验
  experiments: () => http.get('/experiments'),
  experiment: (id) => http.get(`/experiments/${id}`),
  dmMatrix: (id) => http.get(`/experiments/${id}/dm-matrix`),
  // 管理
  dataUpdate: () => http.post('/admin/data/update'),
  tasks: (limit = 20) => http.get('/admin/tasks', { params: { limit } }),
  modelActivate: (id) => http.post(`/admin/models/${id}/activate`),
  modelDeactivate: (id) => http.post(`/admin/models/${id}/deactivate`),
}
