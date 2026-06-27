import { createRouter, createWebHashHistory } from 'vue-router'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('../views/auth/Login.vue'),
    meta: { requiresAuth: false }
  },
  {
    path: '/',
    component: () => import('../layouts/AdminLayout.vue'),
    meta: { requiresAuth: true },
    redirect: '/dashboard',
    children: [
      { path: 'dashboard', name: 'Dashboard', component: () => import('../views/dashboard/index.vue') },
      { path: 'users', name: 'Users', component: () => import('../views/users/index.vue') },
      { path: 'datacollection', name: 'DataCollection', component: () => import('../views/datacollection/index.vue') },
      { path: 'agents', name: 'Agents', component: () => import('../views/agents/index.vue') },
      { path: 'review', name: 'Review', component: () => import('../views/review/index.vue') },
      { path: 'chat', name: 'Chat', component: () => import('../views/chat/index.vue') },
      { path: 'settings', name: 'Settings', component: () => import('../views/settings/index.vue') },
      { path: 'cleaning', name: 'Cleaning', component: () => import('../views/cleaning/index.vue') },
      { path: 'warehouse', name: 'Warehouse', component: () => import('../views/warehouse/index.vue') },
      { path: 'knowledge', name: 'Knowledge', component: () => import('../views/knowledge/index.vue') },
      { path: 'llm-usage', name: 'LlmUsage', component: () => import('../views/llmUsage/index.vue') },
    ]
  }
]

const router = createRouter({
  history: createWebHashHistory(),
  routes
})

router.beforeEach((to, _from, next) => {
  if (to.meta.requiresAuth && !localStorage.getItem('access_token')) {
    next('/login')
  } else {
    next()
  }
})

export default router
