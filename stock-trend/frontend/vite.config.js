import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (/node_modules\/(vue|@vue|vue-router|pinia|axios)\//.test(id)) return 'framework'
          if (id.includes('/node_modules/zrender/')) return 'graphics'
        },
      },
    },
  },
  server: {
    port: 5273,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8091', changeOrigin: true },
    },
  },
})
