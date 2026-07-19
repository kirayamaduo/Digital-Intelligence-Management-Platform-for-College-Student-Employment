import { createRouter, createWebHistory } from 'vue-router'
import { getAccessToken } from '../utils/authStorage'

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
  if (to.meta.requiresAuth && !getAccessToken()) {
    next('/login')
  } else {
    next()
  }
})

export default router
