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

const ic = (inner: string) =>
  `<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">${inner}</svg>`

const menuItems = [
  // 数智概览：仪表盘网格
  { path: '/dashboard', label: '数智概览', icon: ic('<rect x="4" y="4" width="7" height="7" rx="1"/><rect x="13" y="4" width="7" height="7" rx="1"/><rect x="4" y="13" width="7" height="7" rx="1"/><rect x="13" y="13" width="7" height="7" rx="1"/>') },
  // 用户管理：多人
  { path: '/users', label: '用户管理', icon: ic('<circle cx="9" cy="8" r="3"/><path d="M3.5 19c0-3 2.5-5 5.5-5s5.5 2 5.5 5"/><path d="M16 5.6a3 3 0 0 1 0 5.8"/><path d="M17.5 14.2c2 .5 3.5 2 3.5 4.3"/>') },
  // 数据采集：下载入箱
  { path: '/datacollection', label: '数据采集', icon: ic('<path d="M12 3.5v9M8.5 9L12 12.5 15.5 9"/><path d="M4 15.5V19a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3.5"/>') },
  // 数字员工：机器人
  { path: '/agents', label: '数字员工', icon: ic('<rect x="5" y="8" width="14" height="11" rx="2"/><path d="M12 8V4.5M12 4.5h-2.2"/><circle cx="9.5" cy="13" r="1"/><circle cx="14.5" cy="13" r="1"/><path d="M3.5 12.5v2M20.5 12.5v2"/>') },
  // 内容审核：盾牌对勾
  { path: '/review', label: '内容审核', icon: ic('<path d="M12 3.2l7 2.8v5c0 4.4-3 7.4-7 8.8-4-1.4-7-4.4-7-8.8V6z"/><path d="M9 11.8l2 2 4-4"/>') },
  // 讨论群组：双气泡
  { path: '/chat', label: '讨论群组', icon: ic('<path d="M4 5h10v7H7l-3 2.5z"/><path d="M9 12.5V14a1 1 0 0 0 1 1h7l3 2.2V9.5a1 1 0 0 0-1-1h-2.5"/>') },
  { path: '/workflows', label: '任务闭环', icon: ic('<path d="M4 6h6v6H4z"/><path d="M14 12h6v6h-6z"/><path d="M10 9h2.5a3 3 0 0 1 3 3"/><path d="M14 15h-2.5a3 3 0 0 1-3-3"/><path d="M16.5 9.5 15.5 12l2.5-.5"/><path d="M7.5 14.5 8.5 12l-2.5.5"/>') },
  // 数据清洗：漏斗
  { path: '/cleaning', label: '数据清洗', icon: ic('<path d="M4 5h16l-6.2 7.2V19l-3.6 1.8v-8.6z"/>') },
  // 系统设置：齿轮
  { path: '/settings', label: '系统设置', icon: ic('<circle cx="12" cy="12" r="3"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.1 5.1l2.1 2.1M16.8 16.8l2.1 2.1M18.9 5.1l-2.1 2.1M7.2 16.8l-2.1 2.1"/>') },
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
    '/workflows': '任务闭环状态',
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
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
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
