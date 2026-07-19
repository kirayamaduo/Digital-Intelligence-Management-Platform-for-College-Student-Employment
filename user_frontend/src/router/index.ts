import { createRouter, createWebHistory } from 'vue-router'
import { isOnHttps9443, crossPortRedirect, consumeTokenHandoff, HTTP_PORT } from '../utils/portBridge'

// 必须在 createWebHistory 捕获初始 URL 之前消费 token 交接，
// 否则 vue-router 会把带 token 的 hash 重新写回地址栏。
consumeTokenHandoff()

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('../views/auth/Login.vue'),
    meta: { requiresAuth: false }
  },
  {
    path: '/',
    component: () => import('../layouts/UserLayout.vue'),
    meta: { requiresAuth: true },
    redirect: '/home',
    children: [
      { path: 'home', name: 'Home', component: () => import('../views/home/index.vue') },
      { path: 'query', name: 'Query', component: () => import('../views/query/index.vue') },
      { path: 'policy', name: 'Policy', component: () => import('../views/policy/index.vue') },
      { path: 'interview', name: 'Interview', component: () => import('../views/interview/index.vue') },
      { path: 'assessment', name: 'Assessment', component: () => import('../views/assessment/index.vue') },
      { path: 'applications', name: 'Applications', component: () => import('../views/applications/index.vue') },
      { path: 'favorites', name: 'Favorites', component: () => import('../views/favorites/index.vue') },
      { path: 'resume', name: 'Resume', component: () => import('../views/resume/index.vue') },
      { path: 'jobs/:id', name: 'JobDetail', component: () => import('../views/jobDetail/index.vue') },
      { path: 'agents', name: 'Agents', component: () => import('../views/agents/index.vue') },
      { path: 'chat', name: 'Chat', component: () => import('../views/chat/index.vue') },
      { path: 'recommend', name: 'Recommend', component: () => import('../views/recommend/index.vue') },
      { path: 'friends', name: 'Friends', component: () => import('../views/friends/index.vue') },
      { path: 'passport', name: 'Passport', component: () => import('../views/passport/index.vue') },
      { path: 'profile', name: 'Profile', component: () => import('../views/profile/index.vue') },
    ]
  }
]

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes
})

router.beforeEach((to, _from, next) => {
  // 自签 HTTPS(9443) 仅用于模拟面试；其余页面跳回 HTTP(9178)，避免一直顶着证书警告。
  // 跳转会携带 token 交接，保证两端口登录态一致。
  if (isOnHttps9443() && to.path !== '/interview') {
    crossPortRedirect('http:', HTTP_PORT, to.fullPath)
    return
  }
  if (to.meta.requiresAuth && !localStorage.getItem('access_token')) {
    next('/login')
  } else {
    next()
  }
})

export default router
