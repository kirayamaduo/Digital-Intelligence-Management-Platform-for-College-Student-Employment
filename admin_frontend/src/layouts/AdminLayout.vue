<template>
  <div class="admin-layout" :class="{ 'sidebar-collapsed': sidebarCollapsed }">
    <!-- 移动端遮罩 -->
    <div v-if="sidebarOpen" class="sidebar-overlay" @click="sidebarOpen = false"></div>
    <!-- 侧边栏 -->
    <aside class="sidebar" :class="{ collapsed: sidebarCollapsed, open: sidebarOpen }">
      <div class="sidebar-brand">
        <div class="brand-text">
          <h2 class="brand-title">智绘职路</h2>
          <p class="brand-subtitle">高校就业智脑</p>
        </div>
        <button
          class="collapse-btn"
          :title="sidebarCollapsed ? '展开侧栏' : '收起侧栏'"
          :aria-label="sidebarCollapsed ? '展开侧栏' : '收起侧栏'"
          @click="toggleCollapse"
        >
          <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <path :d="sidebarCollapsed ? 'M9 6l6 6-6 6' : 'M15 6l-6 6 6 6'"/>
          </svg>
        </button>
      </div>
      <nav class="sidebar-nav">
        <div v-for="group in menuGroups" :key="group.title" class="nav-group">
          <div class="nav-group-title">{{ group.title }}</div>
          <router-link
            v-for="item in group.items"
            :key="item.path"
            :to="item.path"
            class="nav-item"
            :class="{ active: currentPath === item.path }"
            :title="sidebarCollapsed ? item.label : undefined"
          >
            <span class="nav-icon" v-html="item.icon"></span>
            <span class="nav-label">{{ item.label }}</span>
          </router-link>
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
        <span class="mobile-brand">智绘职路 · 高校就业智脑</span>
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

const sidebarCollapsed = ref(localStorage.getItem('admin_sidebar_collapsed') === '1')
const sidebarOpen = ref(false)
const currentDate = ref('')

// 移动端：切换路由后自动收起抽屉
watch(() => route.path, () => { sidebarOpen.value = false })

function toggleCollapse() {
  sidebarCollapsed.value = !sidebarCollapsed.value
  localStorage.setItem('admin_sidebar_collapsed', sidebarCollapsed.value ? '1' : '0')
}

type NavItem = { path: string; label: string; icon: string }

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
      { path: '/growth-insights', label: '学生成长洞察', icon: ic('<path d="M4 19V9l4-4 4 4 4-6 4 4v12z"/><path d="M7 19v-5M12 19v-7M17 19v-9"/>') },
      { path: '/operations', label: '业务运营', icon: ic('<path d="M4 17V7a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v10"/><path d="M8 21h8"/><path d="M12 17v4"/><path d="M8 10h8M8 14h5"/>') },
      // 数据采集：下载入箱
      { path: '/datacollection', label: '数据采集', icon: ic('<path d="M12 3.5v9M8.5 9L12 12.5 15.5 9"/><path d="M4 15.5V19a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3.5"/>') },
      // 数据清洗：漏斗
      { path: '/cleaning', label: '数据清洗', icon: ic('<path d="M4 5h16l-6.2 7.2V19l-3.6 1.8v-8.6z"/>') },
      // 数据仓库：堆叠
      { path: '/warehouse', label: '数据仓库', icon: ic('<ellipse cx="12" cy="6" rx="7" ry="2.5"/><path d="M5 6v6c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5V6M5 12v6c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5v-6"/>') },
      { path: '/query-logs', label: '问数日志', icon: ic('<path d="M4 6h16v12H4z"/><path d="M8 10h8M8 14h5"/>') },
      // 数智大屏：全屏可视化
      { path: '/bigscreen', label: '数智大屏', icon: ic('<rect x="3" y="4" width="18" height="12" rx="1"/><path d="M8 20h8M12 16v4"/><path d="M7 12l3-3 2 2 4-4"/>') },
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
      // 舆情分析：波形+放大镜
      { path: '/opinion', label: '舆情分析', icon: ic('<path d="M3 12h3l2-5 3 10 2-7 2 4h4"/><circle cx="19" cy="17" r="2.4"/><path d="M20.8 18.8L23 21"/>') },
      // 讨论群组：双气泡
      { path: '/chat', label: '讨论群组', icon: ic('<path d="M4 5h10v7H7l-3 2.5z"/><path d="M9 12.5V14a1 1 0 0 0 1 1h7l3 2.2V9.5a1 1 0 0 0-1-1h-2.5"/>') },
      // 群组管理：盾牌+人
      { path: '/groups', label: '群组管理', icon: ic('<path d="M12 3l7 2.5v5c0 4-3 6.8-7 8-4-1.2-7-4-7-8v-5z"/><circle cx="12" cy="10" r="1.8"/><path d="M9 15c0-1.6 1.3-2.6 3-2.6s3 1 3 2.6"/>') },
      // 文件管理：文档
      { path: '/files', label: '文件管理', icon: ic('<path d="M14 3v5h5"/><path d="M7 3h7l5 5v11a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/>') },
    ],
  },
]

const currentPath = computed(() => route.path)

const pageTitle = computed(() => {
  const map: Record<string, string> = {
    '/dashboard': '数智概览',
    '/users': '用户管理',
    '/growth-insights': '学生成长洞察',
    '/operations': '业务运营',
    '/datacollection': '数据采集',
    '/agents': '数字员工管理',
    '/workflows': '工作流管理',
    '/review': '内容审核',
    '/opinion': '智能舆情分析',
    '/chat': '就业讨论群',
    '/groups': '群组管理',
    '/files': '文件管理',
    '/settings': '模型与设置',
    '/cleaning': '数据清洗',
    '/warehouse': '数据仓库',
    '/query-logs': '智能问数日志',
    '/knowledge': '知识库管理',
    '/llm-usage': 'Token 用量统计',
  }
  return map[route.path] || '智绘职路 · 高校就业智脑'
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
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
}

.collapse-btn {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border: 1px solid var(--border-light);
  border-radius: 6px;
  background: var(--bg-primary);
  color: var(--text-tertiary);
  cursor: pointer;
  transition: all 0.2s;
}
.collapse-btn:hover { color: var(--text-primary); background: var(--bg-secondary); }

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

/* 桌面折叠态：仅留图标，主内容区自适应 */
.admin-layout.sidebar-collapsed .sidebar { width: 68px; }
.admin-layout.sidebar-collapsed .main-content { margin-left: 68px; }
.sidebar.collapsed .brand-text,
.sidebar.collapsed .nav-label,
.sidebar.collapsed .nav-group-title,
.sidebar.collapsed .user-info,
.sidebar.collapsed .sidebar-footer .btn-text { display: none; }
.sidebar.collapsed .sidebar-brand { padding: 24px 0; justify-content: center; }
.sidebar.collapsed .nav-item { justify-content: center; padding: 10px 0; gap: 0; }
.sidebar.collapsed .sidebar-nav { padding: 12px 8px; }
.sidebar.collapsed .sidebar-footer { padding: 16px 0; text-align: center; }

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
  .collapse-btn { display: none; }
  .admin-layout.sidebar-collapsed .sidebar { width: 240px; }
  .admin-layout.sidebar-collapsed .main-content { margin-left: 0; }
  .sidebar.collapsed .brand-text,
  .sidebar.collapsed .nav-label,
  .sidebar.collapsed .nav-group-title,
  .sidebar.collapsed .user-info,
  .sidebar.collapsed .sidebar-footer .btn-text { display: revert; }
  .sidebar.collapsed .nav-item { justify-content: flex-start; padding: 10px 16px; gap: 12px; }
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
