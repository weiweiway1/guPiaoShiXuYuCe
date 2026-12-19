import { defineStore } from 'pinia'
import api from '../api'
import { readUser, clearSession } from '../lib/session'

/** 鉴权状态：JWT 持久化到 localStorage（2h 过期由服务端校验）。 */
export const useAuthStore = defineStore('auth', {
  state: () => ({
    token: localStorage.getItem('token') || '',
    user: readUser(),
  }),
  getters: {
    isLoggedIn: (s) => !!s.token,
    isAdmin: (s) => s.user?.role === 'ADMIN',
  },
  actions: {
    async login(username, password) {
      const resp = await api.login({ username, password })
      const { token, ...user } = resp.data
      this.token = token
      this.user = user
      localStorage.setItem('token', token)
      localStorage.setItem('user', JSON.stringify(user))
    },
    async register(username, password) {
      await api.register({ username, password })
    },
    logout() {
      this.token = ''
      this.user = null
      clearSession()
    },
  },
})
