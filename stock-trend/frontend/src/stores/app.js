import { defineStore } from 'pinia'
import api from '../api'

/** 全局共享状态：股票字典 + 模型清单 + 数据元信息。 */
export const useAppStore = defineStore('app', {
  state: () => ({
    stocks: [],    // [{stock_code, name, industry, board, list_date}]
    models: [],    // [{model_id, model_type, status, metrics_summary, ...}]
    dataMeta: null,
    overview: null,
    loaded: false,
  }),
  getters: {
    activeModels: (s) => s.models.filter((m) => m.status === 'ACTIVE'),
    stockLabels: (s) => Object.fromEntries(s.stocks.map((x) => [x.stock_code, x.name])),
    industries: (s) => [...new Set(s.stocks.map((x) => x.industry))].sort(),
  },
  actions: {
    async load(force = false) {
      if (this.loaded && !force) return
      const [stocks, models, dash] = await Promise.all([
        api.stocks(),
        api.models(),
        api.dashboard(),
      ])
      this.stocks = stocks.data || []
      this.models = models.data || []
      this.overview = dash.data || {}
      this.dataMeta = dash.data?.meta || null
      this.loaded = true
    },
  },
})
