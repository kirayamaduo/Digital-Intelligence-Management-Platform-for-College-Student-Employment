<template>
  <div class="admin-layout">
    <!-- 侧边栏 -->
    <aside class="sidebar" :class="{ collapsed: sidebarCollapsed }">
      <div class="sidebar-brand">
        <h2 class="brand-title">数智管理</h2>
        <p class="brand-subtitle">职业发展平台</p>
      </div>
      <nav class="sidebar-nav">
        <router-link
          v-for="item in menuItems"
          :key="item.path"
          :to="item.path"
          class="nav-item"
          :class="{ active: currentPath === item.path }"
        >
          <span class="nav-icon" v-html="item.icon"></span>
          <span class="nav-label">{{ item.label }}</span>
        </router-link>
      </nav>
      <div class="sidebar-footer">
        <div class="user-info">
          <span class="user-name">{{ authStore.user?.username || '管理员' }}</span>
          <span class="user-role">管理员</span>
        </div>
        <button class="btn btn-text btn-sm" @click="handleLogout">退出登录</button>
      </div>
    </aside>

    <!-- 主内容区 -->
    <main class="main-content">
      <div class="content-header">
        <h1 class="page-title">{{ pageTitle }}</h1>
        <div class="header-meta">
          <span class="meta-date">{{ currentDate }}</span>
        </div>
      </div>
      <div class="content-body">
        <router-view />
      </div>
    </main>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

const sidebarCollapsed = ref(false)
const currentDate = ref('')

const menuItems = [
  { path: '/dashboard', label: '数智概览', icon: '&#x25A0;' },
  { path: '/users', label: '用户管理', icon: '&#x25B6;' },
  { path: '/datacollection', label: '数据采集', icon: '&#x25B2;' },
  { path: '/agents', label: '数字员工', icon: '&#x25C6;' },
  { path: '/review', label: '内容审核', icon: '&#x25CB;' },
  { path: '/chat', label: '讨论群组', icon: '&#x25D8;' },
  { path: '/cleaning', label: '数据清洗', icon: '&#x25E6;' },
  { path: '/settings', label: '系统设置', icon: '&#x2699;' },
]

const currentPath = computed(() => route.path)

const pageTitle = computed(() => {
  const map: Record<string, string> = {
    '/dashboard': '数智概览',
    '/users': '用户管理',
    '/datacollection': '数据采集',
    '/agents': '数字员工管理',
    '/review': '内容审核',
    '/chat': '就业讨论群',
    '/settings': '系统设置',
    '/cleaning': '数据清洗',
  }
  return map[route.path] || '数智管理平台'
})

function handleLogout() {
  authStore.logout()
  router.push('/login')
}

function updateDate() {
  const now = new Date()
  const y = now.getFullYear()
  const m = String(now.getMonth() + 1).padStart(2, '0')
  const d = String(now.getDate()).padStart(2, '0')
  const weekdays = ['星期日', '星期一', '星期二', '星期三', '星期四', '星期五', '星期六']
  currentDate.value = `${y} 年 ${m} 月 ${d} 日 · ${weekdays[now.getDay()]}`
}

onMounted(() => {
  updateDate()
})
</script>

<style scoped>
.admin-layout {
  display: flex;
  min-height: 100vh;
  background: var(--bg-primary);
}

/* 侧边栏 */
.sidebar {
  width: 240px;
  min-height: 100vh;
  border-right: 1px solid var(--border-light);
  display: flex;
  flex-direction: column;
  position: fixed;
  top: 0;
  left: 0;
  bottom: 0;
  background: var(--bg-primary);
  z-index: 100;
  transition: width 0.3s;
}

.sidebar-brand {
  padding: 32px 24px 24px;
  border-bottom: 1px solid var(--border-light);
}

.brand-title {
  font-size: 20px;
  font-weight: 600;
  letter-spacing: 0.15em;
  margin: 0;
  color: var(--text-primary);
}

.brand-subtitle {
  font-size: 12px;
  color: var(--text-tertiary);
  letter-spacing: 0.1em;
  margin-top: 4px;
}

.sidebar-nav {
  flex: 1;
  padding: 16px 12px;
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  color: var(--text-secondary);
  text-decoration: none;
  border: none;
  transition: all 0.2s;
  letter-spacing: 0.05em;
  font-size: 15px;
  border-bottom: 1px solid transparent;
}

.nav-item:hover {
  color: var(--text-primary);
  background: var(--bg-secondary);
}

.nav-item.active {
  color: var(--accent-vermilion);
  border-bottom-color: var(--accent-vermilion);
}

.nav-icon {
  width: 20px;
  text-align: center;
  font-size: 12px;
}

.sidebar-footer {
  padding: 20px 24px;
  border-top: 1px solid var(--border-light);
}

.user-info {
  margin-bottom: 8px;
}

.user-name {
  display: block;
  font-size: 14px;
  font-weight: 600;
}

.user-role {
  font-size: 12px;
  color: var(--text-tertiary);
}

/* 主内容区 */
.main-content {
  flex: 1;
  margin-left: 240px;
  min-height: 100vh;
}

.content-header {
  padding: 32px 48px 16px;
  border-bottom: 1px solid var(--border-light);
  display: flex;
  justify-content: space-between;
  align-items: flex-end;
}

.page-title {
  font-size: 24px;
  font-weight: 600;
  letter-spacing: 0.1em;
  margin: 0;
}

.meta-date {
  font-size: 13px;
  color: var(--text-tertiary);
  letter-spacing: 0.05em;
}

.content-body {
  padding: 32px 48px 48px;
}
</style>
