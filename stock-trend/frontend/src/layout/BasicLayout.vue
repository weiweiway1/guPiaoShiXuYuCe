<template>
  <div class="workspace">
    <a class="skip-content" href="#main-content">跳转至主内容</a>
    <header class="topbar">
      <div class="frame topbar-inner">
        <Brand />
        <nav aria-label="主导航">
          <RouterLink v-for="item in links" :key="item.name" :to="{ name: item.name }">
            {{ pages[item.name] }}
          </RouterLink>
        </nav>
        <div class="account" v-if="auth.isLoggedIn">
          <span class="avatar">{{ auth.user?.username?.slice(0, 1).toUpperCase() }}</span>
          <span class="username">{{ auth.user?.username }} · {{ auth.isAdmin ? '管理员' : '研究员' }}</span>
          <button class="link-button" @click="logout">退出</button>
        </div>
        <RouterLink v-else class="login-link" to="/login">登录</RouterLink>
      </div>
    </header>
    <main id="main-content" tabindex="-1" class="frame">
      <div class="page-heading">
        <div>

          <h1>{{ pages[route.name] }}</h1>
        </div>
        <div class="actions">
          <span v-if="store.dataMeta?.max_date" class="asof">数据截至 <b>{{ store.dataMeta.max_date }}</b></span>
          <button class="refresh" :disabled="loading" @click="reload" aria-label="刷新数据" title="刷新数据">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
              <path d="M20 10a8 8 0 1 0-1.5 7M20 4v6h-6"/>
            </svg>
          </button>
          <RouterLink v-if="route.name === 'dashboard'" class="primary-link" to="/predict">{{ pages.predict }} <span>↗</span></RouterLink>
        </div>
      </div>
      <section class="notice" role="alert" v-if="failed">
        暂时无法加载基础数据，请检查服务连接。
        <button class="link-button" @click="reload">重新加载</button>
      </section>
      <div v-else-if="loading" class="skeleton" role="status">正在加载行情与模型…</div>
      <RouterView v-else />
    </main>
    <footer>{{ title }} <span>·</span> 仅供学术研究，不构成投资建议</footer>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAppStore } from '../stores/app'
import { useAuthStore } from '../stores/auth'
import { pages, title } from '../lib/theme'
import Brand from '../components/Brand.vue'

const store = useAppStore()
const auth = useAuthStore()
const router = useRouter()
const route = useRoute()
const loading = ref(!store.loaded)
const failed = ref(false)
const links = computed(() => router.options.routes.find(r => r.path === '/').children
  .filter(r => !r.meta.requiresAdmin || auth.isAdmin))

async function reload() {
  loading.value = true
  failed.value = false
  try {
    await store.load(true)
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}

function logout() {
  auth.logout()
  router.replace('/')
}
onMounted(reload)
</script>
