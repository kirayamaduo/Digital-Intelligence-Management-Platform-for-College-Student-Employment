<template>
  <div class="user-layout">
    <!-- 侧边栏 -->
    <aside class="sidebar">
      <div class="sidebar-brand">
        <h2 class="brand-title">数智管理</h2>
        <p class="brand-subtitle">学生用户中心</p>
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
          <span class="user-name">{{ authStore.user?.nickname || authStore.user?.username || '同学' }}</span>
          <span class="user-role">普通用户</span>
        </div>
        <button class="btn btn-text btn-sm" @click="handleLogout">退出登录</button>
      </div>
    </aside>

    <!-- 主内容区 -->
    <main class="main-content">
      <div class="content-header">
        <div>
          <h1 class="page-title">{{ pageTitle }}</h1>
          <div class="page-subtitle">{{ pageSubtitle }}</div>
        </div>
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

const currentDate = ref('')

const ic = (inner: string) =>
  `<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">${inner}</svg>`

const menuItems = [
  // 就业资讯：报刊/文章
  { path: '/home', label: '就业资讯', icon: ic('<rect x="5" y="3.5" width="14" height="17" rx="1"/><path d="M8.5 8h7M8.5 12h7M8.5 16h4"/>') },
  // 智能问数：放大镜 + 柱状
  { path: '/query', label: '智能问数', icon: ic('<circle cx="10.5" cy="10.5" r="6"/><path d="M20 20l-4.2-4.2"/><path d="M8.5 12.5v-1.5M10.5 12.5v-3.5M12.5 12.5v-2.5"/>') },
  // 数字员工：机器人
  { path: '/agents', label: '数字员工', icon: ic('<rect x="5" y="8" width="14" height="11" rx="2"/><path d="M12 8V4.5M12 4.5h-2.2"/><circle cx="9.5" cy="13" r="1"/><circle cx="14.5" cy="13" r="1"/><path d="M3.5 12.5v2M20.5 12.5v2"/>') },
  // 讨论交流：双气泡
  { path: '/chat', label: '讨论交流', icon: ic('<path d="M4 5h10v7H7l-3 2.5z"/><path d="M9 12.5V14a1 1 0 0 0 1 1h7l3 2.2V9.5a1 1 0 0 0-1-1h-2.5"/>') },
  // 智能推荐：星芒
  { path: '/recommend', label: '智能推荐', icon: ic('<path d="M12 3.5l2 5.2 5.2 2-5.2 2-2 5.2-2-5.2-5.2-2 5.2-2z"/>') },
  // 个人画像：用户
  { path: '/profile', label: '个人画像', icon: ic('<circle cx="12" cy="8" r="3.4"/><path d="M5.5 20c0-3.4 2.9-5.6 6.5-5.6s6.5 2.2 6.5 5.6"/>') },
]

const currentPath = computed(() => route.path)

const titleMap: Record<string, [string, string]> = {
  '/home': ['就业资讯', '政策 · 岗位 · 资讯'],
  '/query': ['智能问数', '自然语言 → 受控查询 → 图表与解释'],
  '/agents': ['数字员工', '由模型与受控技能组成的业务型助手'],
  '/chat': ['讨论交流', '群聊 · 群内 @数字员工 · 内容自动审核'],
  '/recommend': ['智能推荐', '基于画像相似度的讨论组撮合'],
  '/profile': ['个人画像', '画像是推荐、问数与社交撮合的基础'],
}

const pageTitle = computed(() => titleMap[route.path]?.[0] || '数智管理用户中心')
const pageSubtitle = computed(() => titleMap[route.path]?.[1] || '')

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
.user-layout { display: flex; min-height: 100vh; background: var(--bg-primary); }

.sidebar {
  width: 240px;
  min-height: 100vh;
  border-right: 1px solid var(--border-light);
  display: flex;
  flex-direction: column;
  position: fixed;
  top: 0; left: 0; bottom: 0;
  background: var(--bg-primary);
  z-index: 100;
}
.sidebar-brand { padding: 32px 24px 24px; border-bottom: 1px solid var(--border-light); }
.brand-title { font-size: 20px; font-weight: 600; letter-spacing: 0.15em; margin: 0; color: var(--text-primary); }
.brand-subtitle { font-size: 12px; color: var(--text-tertiary); letter-spacing: 0.1em; margin-top: 4px; }
.sidebar-nav { flex: 1; padding: 16px 12px; }
.nav-item {
  display: flex; align-items: center; gap: 12px;
  padding: 12px 16px; color: var(--text-secondary);
  text-decoration: none; border: none; transition: all 0.2s;
  letter-spacing: 0.05em; font-size: 15px;
  border-bottom: 1px solid transparent;
}
.nav-item:hover { color: var(--text-primary); background: var(--bg-secondary); border-bottom-color: transparent; }
.nav-item.active { color: var(--accent-vermilion); border-bottom-color: var(--accent-vermilion); }
.nav-icon { width: 20px; display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; }
.sidebar-footer { padding: 20px 24px; border-top: 1px solid var(--border-light); }
.user-info { margin-bottom: 8px; }
.user-name { display: block; font-size: 14px; font-weight: 600; }
.user-role { font-size: 12px; color: var(--text-tertiary); }

.main-content { flex: 1; margin-left: 240px; min-height: 100vh; }
.content-header {
  padding: 32px 48px 16px;
  border-bottom: 1px solid var(--border-light);
  display: flex; justify-content: space-between; align-items: flex-end;
}
.page-title { font-size: 24px; font-weight: 600; letter-spacing: 0.1em; margin: 0; }
.page-subtitle { font-size: 13px; color: var(--text-tertiary); margin-top: 4px; letter-spacing: 0.03em; }
.meta-date { font-size: 13px; color: var(--text-tertiary); letter-spacing: 0.05em; }
.content-body { padding: 32px 48px 48px; }
</style>
