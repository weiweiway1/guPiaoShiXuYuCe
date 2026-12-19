import { createRouter, createWebHistory } from 'vue-router'
import { readUser } from '../lib/session'
import { title } from '../lib/theme'
import BasicLayout from '../layout/BasicLayout.vue'

const router = createRouter({
  history: createWebHistory(),
  scrollBehavior: () => ({ top: 0 }),
  routes: [
    { path: '/:pathMatch(.*)*', redirect: '/' },
    {
      path: '/login',
      name: 'login',
      component: () => import('../views/Login.vue'),
      meta: { title: '登录' },
    },
    {
      path: '/',
      component: BasicLayout,
      children: [
        { path: '', name: 'dashboard', component: () => import('../views/Dashboard.vue'), meta: { title: '仪表盘' } },
        { path: 'analysis', name: 'analysis', component: () => import('../views/TrendAnalysis.vue'), meta: { title: '趋势分析' } },
        { path: 'predict', name: 'predict', component: () => import('../views/Prediction.vue'), meta: { title: '趋势预测', requiresAuth: true } },
        { path: 'models', name: 'models', component: () => import('../views/ModelCompare.vue'), meta: { title: '模型对比' } },
        { path: 'admin', name: 'admin', component: () => import('../views/Admin.vue'), meta: { title: '系统管理', requiresAuth: true, requiresAdmin: true } },
      ],
    },
  ],
})

// 路由守卫：预测页需登录，管理页需 ADMIN
router.beforeEach((to) => {
  const user = readUser()
  const token = localStorage.getItem('token')
  if (to.meta.requiresAuth && !token) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  if (to.meta.requiresAdmin && user?.role !== 'ADMIN') {
    return { path: '/' }
  }
})

router.afterEach(to => {
  document.title = to.meta.title ? to.meta.title + ' · ' + title : title
})

export default router
