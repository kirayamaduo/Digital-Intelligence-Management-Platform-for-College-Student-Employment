<template>
  <div class="admin-layout">
    <!-- 移动端遮罩 -->
    <div v-if="sidebarOpen" class="sidebar-overlay" @click="sidebarOpen = false"></div>
    <!-- 侧边栏 -->
    <aside class="sidebar" :class="{ collapsed: sidebarCollapsed, open: sidebarOpen }">
      <div class="sidebar-brand">
        <h2 class="brand-title">数智职导</h2>
        <p class="brand-subtitle">数据 · AI 中台</p>
      </div>
      <nav class="sidebar-nav">
        <div v-for="group in menuGroups" :key="group.title" class="nav-group">
          <div class="nav-group-title">{{ group.title }}</div>
          <template v-for="item in group.items" :key="item.path || item.label">
            <router-link
              v-if="!item.disabled"
              :to="item.path"
              class="nav-item"
              :class="{ active: currentPath === item.path }"
            >
              <span class="nav-icon" v-html="item.icon"></span>
              <span class="nav-label">{{ item.label }}</span>
            </router-link>
            <span v-else class="nav-item nav-item-disabled">
              <span class="nav-icon" v-html="item.icon"></span>
              <span class="nav-label">{{ item.label }}</span>
              <span class="nav-badge">规划中</span>
            </span>
          </template>
        </div>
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
      <!-- 移动端顶栏 -->
      <div class="mobile-topbar">
        <button class="hamburger" @click="sidebarOpen = true" aria-label="打开菜单">
          <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
        </button>
        <span class="mobile-brand">数智职导 · 中台</span>
      </div>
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
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

const sidebarCollapsed = ref(false)
const sidebarOpen = ref(false)
const currentDate = ref('')

// 移动端：切换路由后自动收起抽屉
watch(() => route.path, () => { sidebarOpen.value = false })

type NavItem = { path: string; label: string; icon: string; disabled?: boolean }

const ic = (inner: string) =>
  `<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">${inner}</svg>`

const menuGroups: { title: string; items: NavItem[] }[] = [
  {
    title: '数据域',
    items: [
      // 数智概览：仪表盘网格
      { path: '/dashboard', label: '数智概览', icon: ic('<rect x="4" y="4" width="7" height="7" rx="1"/><rect x="13" y="4" width="7" height="7" rx="1"/><rect x="4" y="13" width="7" height="7" rx="1"/><rect x="13" y="13" width="7" height="7" rx="1"/>') },
      // 用户管理：多人
      { path: '/users', label: '用户管理', icon: ic('<circle cx="9" cy="8" r="3"/><path d="M3.5 19c0-3 2.5-5 5.5-5s5.5 2 5.5 5"/><path d="M16 5.6a3 3 0 0 1 0 5.8"/><path d="M17.5 14.2c2 .5 3.5 2 3.5 4.3"/>') },
      { path: '/operations', label: '业务运营', icon: ic('<path d="M4 17V7a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v10"/><path d="M8 21h8"/><path d="M12 17v4"/><path d="M8 10h8M8 14h5"/>') },
      // 数据采集：下载入箱
      { path: '/datacollection', label: '数据采集', icon: ic('<path d="M12 3.5v9M8.5 9L12 12.5 15.5 9"/><path d="M4 15.5V19a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3.5"/>') },
      // 数据清洗：漏斗
      { path: '/cleaning', label: '数据清洗', icon: ic('<path d="M4 5h16l-6.2 7.2V19l-3.6 1.8v-8.6z"/>') },
      // 数据仓库：堆叠
      { path: '/warehouse', label: '数据仓库', icon: ic('<ellipse cx="12" cy="6" rx="7" ry="2.5"/><path d="M5 6v6c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5V6M5 12v6c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5v-6"/>') },
      { path: '/query-logs', label: '问数日志', icon: ic('<path d="M4 6h16v12H4z"/><path d="M8 10h8M8 14h5"/>') },
    ],
  },
  {
    title: 'AI 域',
    items: [
      // 数字员工：机器人
      { path: '/agents', label: '数字员工', icon: ic('<rect x="5" y="8" width="14" height="11" rx="2"/><path d="M12 8V4.5M12 4.5h-2.2"/><circle cx="9.5" cy="13" r="1"/><circle cx="14.5" cy="13" r="1"/><path d="M3.5 12.5v2M20.5 12.5v2"/>') },
      // 工作流管理：编排节点
      { path: '/workflows', label: '工作流管理', icon: ic('<rect x="3.5" y="5" width="5.5" height="5.5" rx="1"/><rect x="15" y="5" width="5.5" height="5.5" rx="1"/><rect x="9.25" y="14" width="5.5" height="5.5" rx="1"/><path d="M9 7.75h6M12 10.5v3.5"/>') },
      // 系统设置：齿轮（含模型/技能配置）
      { path: '/settings', label: '模型与设置', icon: ic('<circle cx="12" cy="12" r="3"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.1 5.1l2.1 2.1M16.8 16.8l2.1 2.1M18.9 5.1l-2.1 2.1M7.2 16.8l-2.1 2.1"/>') },
      // 知识库管理：书本
      { path: '/knowledge', label: '知识库管理', icon: ic('<path d="M5 4.5h9a2 2 0 0 1 2 2v13l-5.5-2.5L5 19z"/><path d="M16 6.5h3v13l-3-1.4"/>') },
      { path: '/llm-usage', label: 'Token 统计', icon: ic('<path d="M4 18V6M8 18V10M12 18V4M16 18v-6M20 18V8"/>') },
    ],
  },
  {
    title: '治理域',
    items: [
      // 内容审核：盾牌对勾
      { path: '/review', label: '内容审核', icon: ic('<path d="M12 3.2l7 2.8v5c0 4.4-3 7.4-7 8.8-4-1.4-7-4.4-7-8.8V6z"/><path d="M9 11.8l2 2 4-4"/>') },
      // 讨论群组：双气泡
      { path: '/chat', label: '讨论群组', icon: ic('<path d="M4 5h10v7H7l-3 2.5z"/><path d="M9 12.5V14a1 1 0 0 0 1 1h7l3 2.2V9.5a1 1 0 0 0-1-1h-2.5"/>') },
    ],
  },
]

const currentPath = computed(() => route.path)

const pageTitle = computed(() => {
  const map: Record<string, string> = {
    '/dashboard': '数智概览',
    '/users': '用户管理',
    '/operations': '业务运营',
    '/datacollection': '数据采集',
    '/agents': '数字员工管理',
    '/workflows': '工作流管理',
    '/review': '内容审核',
    '/chat': '就业讨论群',
    '/settings': '模型与设置',
    '/cleaning': '数据清洗',
    '/warehouse': '数据仓库',
    '/query-logs': '智能问数日志',
    '/knowledge': '知识库管理',
    '/llm-usage': 'Token 用量统计',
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
  padding: 12px 12px;
  overflow-y: auto;
}

.nav-group { margin-bottom: 12px; }
.nav-group-title {
  font-size: 11px;
  color: var(--text-tertiary);
  letter-spacing: 0.2em;
  padding: 8px 16px 4px;
  font-weight: 600;
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 16px;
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
  color: var(--accent-indigo);
  border-bottom-color: var(--accent-indigo);
}

.nav-item-disabled { color: var(--text-tertiary); cursor: default; opacity: 0.6; }
.nav-item-disabled:hover { background: transparent; color: var(--text-tertiary); }
.nav-badge {
  margin-left: auto;
  font-size: 10px;
  letter-spacing: 0.05em;
  color: var(--text-tertiary);
  border: 1px solid var(--border-light);
  border-radius: 2px;
  padding: 1px 5px;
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

/* 移动端顶栏 / 抽屉（桌面默认隐藏） */
.mobile-topbar { display: none; }
.sidebar-overlay { display: none; }

@media (max-width: 768px) {
  .sidebar {
    transform: translateX(-100%);
    transition: transform 0.25s ease;
    box-shadow: 2px 0 16px rgba(0, 0, 0, 0.12);
    z-index: 110;
  }
  .sidebar.open { transform: translateX(0); }
  .sidebar-overlay {
    display: block; position: fixed; inset: 0;
    background: rgba(0, 0, 0, 0.35); z-index: 105;
  }
  .main-content { margin-left: 0; }
  .mobile-topbar {
    display: flex; align-items: center; gap: 12px;
    padding: 10px 16px; border-bottom: 1px solid var(--border-light);
    position: sticky; top: 0; background: var(--bg-primary); z-index: 80;
  }
  .hamburger {
    display: inline-flex; background: none; border: none; cursor: pointer;
    color: var(--text-primary); padding: 4px;
  }
  .mobile-brand { font-size: 15px; font-weight: 600; letter-spacing: 0.1em; }
  .content-header { padding: 18px 20px 12px; flex-wrap: wrap; gap: 8px; }
  .page-title { font-size: 20px; }
  .content-body { padding: 20px; }
}
</style>
