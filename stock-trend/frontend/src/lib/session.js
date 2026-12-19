export function readUser() {
  try {
    return JSON.parse(localStorage.getItem('user') || 'null')
  } catch {
    localStorage.removeItem('user')
    localStorage.removeItem('token')
    return null
  }
}

export function clearSession() {
  localStorage.removeItem('user')
  localStorage.removeItem('token')
}

// 仅允许返回本站已注册的页面，避免登录后的外部跳转。
export function destination(router, requested, admin) {
  const fallback = admin ? '/admin' : '/predict'
  if (typeof requested !== 'string' || !/^\/(?![/\\])/.test(requested)) return fallback
  const target = router.resolve(requested)
  if (!target.name || target.name === 'login' || (target.meta.requiresAdmin && !admin)) return fallback
  return target.fullPath
}
