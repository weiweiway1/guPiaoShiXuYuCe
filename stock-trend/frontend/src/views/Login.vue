<template>
  <main class="login-screen">
    <section class="login-art">
      <Brand />
      <div class="login-copy">
        <span class="eyebrow">{{ market }}</span>
        <h1>{{ title }}</h1>
        <p>{{ pages.curve ? '沿着期限曲线，观察利率变化。' : '从量价走势到模型预测，逐日回看。' }}</p>
      </div>
      <svg viewBox="0 0 680 410" fill="none" aria-hidden="true">
        <path v-for="i in 36" :key="i" :d="wave(i)" stroke="currentColor" :opacity="0.16 + i / 56" stroke-width="1.35"/>
      </svg>
    </section>
    <section class="login-content">
      <form @submit.prevent="submit">
        <Brand />
        <h2>{{ register ? '创建研究账户' : '登录研究台' }}</h2>
        <p>{{ register ? '注册后可使用预测与分析功能。' : '登录后可查看模型预测结果。' }}</p>
        <label for="user">用户名</label>
        <input id="user" v-model.trim="username" autocomplete="username" :minlength="register ? 3 : 1" maxlength="32" required :placeholder="register ? '3 至 32 个字符' : '请输入用户名'">
        <label for="password">密码</label>
        <input id="password" v-model="password" type="password" :autocomplete="register ? 'new-password' : 'current-password'" :minlength="register ? 6 : 1" required :placeholder="register ? '至少 6 个字符' : '请输入密码'">
        <button class="primary-link" :disabled="loading">{{ loading ? '正在提交…' : register ? '注册并登录' : '登录' }}</button>
        <div class="form-links">
          <RouterLink to="/">← 返回概览</RouterLink>
          <button type="button" class="link-button" :disabled="loading" @click="toggle">{{ register ? '已有账户，去登录' : '注册账户' }}</button>
        </div>
      </form>
    </section>
  </main>
</template>

<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { destination } from '../lib/session'
import { market, pages, title } from '../lib/theme'
import Brand from '../components/Brand.vue'

const username = ref('')
const password = ref('')
const register = ref(false)
const loading = ref(false)
const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const wave = i => `M-5 ${220 + i * 4} C175 ${185 - i * 4}, 345 ${525 - 7 * i}, 470 ${204 - i * 2} S660 ${95 + i * 6}, 720 ${35 + i * 5}`

function toggle() {
  register.value = !register.value
  password.value = ''
}

async function submit() {
  if (loading.value || !username.value) return
  loading.value = true
  try {
    if (register.value) {
      await auth.register(username.value, password.value)
      register.value = false
    }
    await auth.login(username.value, password.value)
    await router.replace(destination(router, route.query.redirect, auth.isAdmin))
  } catch {
    password.value = ''
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-screen { display:grid; grid-template-columns: 49% 1fr; min-height:100dvh; background:white }
.login-art { position:relative; isolation:isolate; overflow:hidden; padding:8%; color:white; background:linear-gradient(140deg,#0b1d34,var(--deep)) }
.login-art > svg { position:absolute; bottom:-2%; left:0; width:100%; color:var(--line); z-index:-1 }
.login-copy { margin-top:22vh }
.login-copy .eyebrow { color:var(--line) }
.login-copy h1 { font-size:clamp(24px,2.7vw,48px); margin:18px 0 12px }
.login-copy p { color:#d4e3ed; font-size:16px }
.login-content { display:grid; place-items:center; padding:32px }
form { width:min(100%,370px) }
form .brand { display:none }
h2 { font-size:28px; margin:24px 0 10px }
form p { color:var(--muted); margin:0 0 36px }
form label { display:block; font-weight:600; margin:22px 0 9px }
input { font:inherit; width:100%; padding:14px; color:inherit; border:1px solid var(--border); border-radius:9px; background:#f9fafc }
.primary-link { width:100%; margin:28px 0 20px; height:47px }
.form-links { display:flex; justify-content:space-between; align-items:center }
@media(max-width:760px){ .login-screen { grid-template-columns:1fr } .login-art { display:none } form .brand { display:inline-flex; color:var(--ink) } }
</style>
