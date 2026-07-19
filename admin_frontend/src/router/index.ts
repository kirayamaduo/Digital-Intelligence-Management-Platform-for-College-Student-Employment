import { createRouter, createWebHistory } from 'vue-router'

function tokenRole(token: string | null) {
  if (!token) return ''
  try {
    const payload = token.split('.')[1]
    const normalized = payload.replace(/-/g, '+').replace(/_/g, '/')
    const padded = normalized.padEnd(Math.ceil(normalized.length / 4) * 4, '=')
    const json = decodeURIComponent(
      Array.from(atob(padded), c => `%${c.charCodeAt(0).toString(16).padStart(2, '0')}`).join('')
    )
    return JSON.parse(json)?.role || ''
  } catch {
    return ''
  }
}

function clearAuth() {
  localStorage.removeItem('access_token')
  localStorage.removeItem('refresh_token')
}

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('../views/auth/Login.vue'),
    meta: { requiresAuth: false }
  },
  {
    path: '/bigscreen',
    name: 'BigScreen',
    component: () => import('../views/bigscreen/index.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/',
    component: () => import('../layouts/AdminLayout.vue'),
    meta: { requiresAuth: true },
    redirect: '/dashboard',
    children: [
      { path: 'dashboard', name: 'Dashboard', component: () => import('../views/dashboard/index.vue') },
      { path: 'users', name: 'Users', component: () => import('../views/users/index.vue') },
      { path: 'growth-insights', name: 'GrowthInsights', component: () => import('../views/growthInsights/index.vue') },
      { path: 'operations', name: 'Operations', component: () => import('../views/operations/index.vue') },
      { path: 'datacollection', name: 'DataCollection', component: () => import('../views/datacollection/index.vue') },
      { path: 'agents', name: 'Agents', component: () => import('../views/agents/index.vue') },
      { path: 'review', name: 'Review', component: () => import('../views/review/index.vue') },
      { path: 'opinion', name: 'Opinion', component: () => import('../views/opinion/index.vue') },
      { path: 'chat', name: 'Chat', component: () => import('../views/chat/index.vue') },
      { path: 'groups', name: 'Groups', component: () => import('../views/groups/index.vue') },
      { path: 'files', name: 'Files', component: () => import('../views/files/index.vue') },
      { path: 'workflows', name: 'Workflows', component: () => import('../views/workflows/index.vue') },
      { path: 'settings', name: 'Settings', component: () => import('../views/settings/index.vue') },
      { path: 'cleaning', name: 'Cleaning', component: () => import('../views/cleaning/index.vue') },
      { path: 'warehouse', name: 'Warehouse', component: () => import('../views/warehouse/index.vue') },
      { path: 'query-logs', name: 'QueryLogs', component: () => import('../views/queryLogs/index.vue') },
      { path: 'knowledge', name: 'Knowledge', component: () => import('../views/knowledge/index.vue') },
      { path: 'llm-usage', name: 'LlmUsage', component: () => import('../views/llmUsage/index.vue') },
    ]
  }
]

const router = createRouter({
  // history 模式：base 取自 vite 的 BASE_URL（dev 为 '/'，生产构建 --base=/admin/ 时为 '/admin/'）
  history: createWebHistory(import.meta.env.BASE_URL),
  routes
})

router.beforeEach((to, _from, next) => {
  if (!to.meta.requiresAuth) {
    next()
    return
  }
  const token = localStorage.getItem('access_token')
  if (!token) {
    next('/login')
    return
  }
  const role = tokenRole(token)
  if (role && role !== 'admin') {
    clearAuth()
    next({ path: '/login', query: { reason: 'admin-only' } })
    return
  }
  next()
})

export default router
