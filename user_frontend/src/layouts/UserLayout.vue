<template>
  <div class="user-layout">
    <!-- 移动端遮罩 -->
    <div v-if="sidebarOpen" class="sidebar-overlay" @click="sidebarOpen = false"></div>
    <!-- 侧边栏 -->
    <aside class="sidebar" :class="{ open: sidebarOpen }">
      <div class="sidebar-brand">
        <h2 class="brand-title">数智职导</h2>
        <p class="brand-subtitle">学生 · 求职服务中心</p>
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
          <span class="user-name">{{ authStore.user?.nickname || authStore.user?.username || '同学' }}</span>
          <span class="user-role">普通用户</span>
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
        <span class="mobile-brand">数智职导</span>
      </div>
      <div class="content-header">
        <div>
          <h1 class="page-title">{{ pageTitle }}</h1>
          <div class="page-subtitle">{{ pageSubtitle }}</div>
        </div>
        <div class="header-meta">
          <div class="notif-wrap">
            <button class="notif-bell" @click="toggleNotif" aria-label="消息通知">
              <span v-html="bellIcon"></span>
              <span v-if="unread > 0" class="notif-dot">{{ unread > 99 ? '99+' : unread }}</span>
            </button>
            <div v-if="notifOpen" class="notif-panel">
              <div class="notif-head">
                <span>消息通知</span>
                <a v-if="unread > 0" href="javascript:void(0)" @click="readAll">全部已读</a>
              </div>
              <div v-if="!notifications.length" class="notif-empty">暂无消息</div>
              <div v-else class="notif-list">
                <div
                  v-for="n in notifications"
                  :key="n.id"
                  class="notif-item"
                  :class="{ unread: !n.is_read }"
                  @click="openNotif(n)"
                >
                  <div class="notif-item-title">
                    <span class="notif-type" :class="'t-' + n.type"></span>{{ n.title }}
                  </div>
                  <div class="notif-item-body">{{ n.content }}</div>
                  <div class="notif-item-time">{{ formatTime(n.created_at) }}</div>
                </div>
              </div>
            </div>
          </div>
          <span class="meta-date">{{ currentDate }}</span>
        </div>
      </div>
      <div class="content-body">
        <router-view />
      </div>
    </main>

    <OnboardingWizard v-if="showOnboarding" @done="finishOnboarding" />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import api from '../api'
import OnboardingWizard from '../components/OnboardingWizard.vue'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

const currentDate = ref('')
const showOnboarding = ref(false)
const sidebarOpen = ref(false)

// 移动端：切换路由后自动收起抽屉
watch(() => route.path, () => { sidebarOpen.value = false })

function onboardingKey(uid: number) {
  return `onboarding_done_${uid}`
}

function checkOnboarding() {
  const u = authStore.user
  if (!u?.id) return
  if (sessionStorage.getItem('force_onboarding')) {
    sessionStorage.removeItem('force_onboarding')
    showOnboarding.value = true
    return
  }
  showOnboarding.value = !localStorage.getItem(onboardingKey(u.id))
}

function finishOnboarding() {
  const uid = authStore.user?.id
  if (uid) localStorage.setItem(onboardingKey(uid), '1')
  showOnboarding.value = false
}

watch(() => authStore.user?.id, () => checkOnboarding(), { immediate: true })

const bellIcon = `<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9a6 6 0 0 1 12 0c0 5 2 6 2 6H4s2-1 2-6"/><path d="M10 20a2 2 0 0 0 4 0"/></svg>`

const ic = (inner: string) =>
  `<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">${inner}</svg>`

type NavItem = { path?: string; label: string; icon: string; disabled?: boolean }
const menuGroups: { title: string; items: NavItem[] }[] = [
  {
    title: '发现',
    items: [
      // 就业资讯：报刊/文章
      { path: '/home', label: '就业资讯', icon: ic('<rect x="5" y="3.5" width="14" height="17" rx="1"/><path d="M8.5 8h7M8.5 12h7M8.5 16h4"/>') },
    ],
  },
  {
    title: '求职助手',
    items: [
      // 简历优化：文档
      { path: '/resume', label: '简历优化', icon: ic('<rect x="5.5" y="3.5" width="13" height="17" rx="1"/><path d="M9 8h6M9 12h6M9 16h3"/>') },
      // 就业数据问答：放大镜 + 柱状
      { path: '/query', label: '就业数据问答', icon: ic('<circle cx="10.5" cy="10.5" r="6"/><path d="M20 20l-4.2-4.2"/><path d="M8.5 12.5v-1.5M10.5 12.5v-3.5M12.5 12.5v-2.5"/>') },
      // 政策问答：检索增强问答（书 + 问号）
      { path: '/policy', label: '政策问答', icon: ic('<path d="M5 4.5h9a2 2 0 0 1 2 2v13l-5.5-2.5L5 19.5z"/><path d="M10.5 9.2a1.6 1.6 0 1 1 2 1.5c-.7.3-1 .7-1 1.4M11.5 14.2h.01"/>') },
      // 模拟面试：麦克风
      { path: '/interview', label: '模拟面试', icon: ic('<rect x="9.5" y="3.5" width="5" height="10" rx="2.5"/><path d="M6 11a6 6 0 0 0 12 0M12 17v3.5"/>') },
      { path: '/assessment', label: '职业测评', icon: ic('<circle cx="12" cy="12" r="8"/><path d="M12 8v4l2.5 2.5"/><path d="M8 3.5h8"/>') },
      { path: '/applications', label: '我的投递', icon: ic('<rect x="5" y="4" width="14" height="16" rx="1"/><path d="M9 9h6M9 13h4"/><path d="M8 4V2.5h8V4"/>') },
    ],
  },
  {
    title: 'AI 助手',
    items: [
      // 数字员工：机器人
      { path: '/agents', label: '数字员工', icon: ic('<rect x="5" y="8" width="14" height="11" rx="2"/><path d="M12 8V4.5M12 4.5h-2.2"/><circle cx="9.5" cy="13" r="1"/><circle cx="14.5" cy="13" r="1"/><path d="M3.5 12.5v2M20.5 12.5v2"/>') },
    ],
  },
  {
    title: '圈子',
    items: [
      // 讨论交流：双气泡
      { path: '/chat', label: '讨论交流', icon: ic('<path d="M4 5h10v7H7l-3 2.5z"/><path d="M9 12.5V14a1 1 0 0 0 1 1h7l3 2.2V9.5a1 1 0 0 0-1-1h-2.5"/>') },
      // 智能推荐：星芒
      { path: '/recommend', label: '智能推荐', icon: ic('<path d="M12 3.5l2 5.2 5.2 2-5.2 2-2 5.2-2-5.2-5.2-2 5.2-2z"/>') },
      { path: '/friends', label: '好友', icon: ic('<circle cx="9" cy="8" r="3"/><path d="M3.5 19c0-3 2.5-5 5.5-5s5.5 2 5.5 5"/><path d="M16 5.6a3 3 0 0 1 0 5.8"/><path d="M17.5 14.2c2 .5 3.5 2 3.5 4.3"/>') },
    ],
  },
  {
    title: '我的',
    items: [
      // 个人画像：用户
      { path: '/profile', label: '个人画像', icon: ic('<circle cx="12" cy="8" r="3.4"/><path d="M5.5 20c0-3.4 2.9-5.6 6.5-5.6s6.5 2.2 6.5 5.6"/>') },
      { path: '/favorites', label: '我的收藏', icon: ic('<path d="M12 20.5l-1.1-1C6.5 15.2 3.5 12.4 3.5 8.9 3.5 6.3 5.5 4.2 8 4.2c1.4 0 2.7.7 3.5 1.7.8-1 2.1-1.7 3.5-1.7 2.5 0 4.5 2.1 4.5 4.7 0 3.5-3 6.3-7.5 10.6z"/>') },
    ],
  },
]

const currentPath = computed(() => route.path)

const titleMap: Record<string, [string, string]> = {
  '/home': ['就业资讯', '政策 · 岗位 · 资讯'],
  '/resume': ['简历优化', '结构化简历 · 简历顾问 AI 评分与改写建议'],
  '/query': ['就业数据问答', '自然语言 → 受控查询 → 图表与解释'],
  '/policy': ['政策问答', 'RAG 检索增强 · 基于政策资讯库回答并标注来源'],
  '/interview': ['模拟面试', '多面试官协作 · 逐轮提问 + 多维度评分报告'],
  '/assessment': ['职业测评', '兴趣价值观问卷 · 职业规划师 AI 解读 · 方向推荐'],
  '/applications': ['我的投递', '岗位投递进度追踪 · 待投递 → Offer'],
  '/agents': ['数字员工', '由模型与受控技能组成的业务型助手'],
  '/chat': ['讨论交流', '群聊 · 群内 @数字员工 · 内容自动审核'],
  '/recommend': ['智能推荐', '基于画像相似度的讨论组撮合'],
  '/friends': ['好友', '搜索同学 · 好友申请 · 通讯录'],
  '/profile': ['个人画像', '画像是推荐、问数与社交撮合的基础'],
  '/favorites': ['我的收藏', '收藏岗位与政策资讯 · 稍后查阅'],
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

// ---- 消息通知 ----
const unread = ref(0)
const notifOpen = ref(false)
const notifications = ref<any[]>([])
let pollTimer: number | undefined

async function fetchUnread() {
  try {
    const res: any = await api.get('/api/v1/notifications/unread-count')
    unread.value = res.data?.count || 0
  } catch { /* ignore */ }
}

async function fetchNotifications() {
  try {
    const res: any = await api.get('/api/v1/notifications', { params: { limit: 20 } })
    notifications.value = res.data || []
  } catch { notifications.value = [] }
}

function toggleNotif() {
  notifOpen.value = !notifOpen.value
  if (notifOpen.value) fetchNotifications()
}

async function openNotif(n: any) {
  if (!n.is_read) {
    try { await api.post(`/api/v1/notifications/${n.id}/read`) } catch { /* ignore */ }
    n.is_read = true
    unread.value = Math.max(0, unread.value - 1)
  }
  if (n.link) {
    notifOpen.value = false
    router.push(n.link)
  }
}

async function readAll() {
  try { await api.post('/api/v1/notifications/read-all') } catch { /* ignore */ }
  notifications.value.forEach(n => (n.is_read = true))
  unread.value = 0
}

function formatTime(t: string) {
  if (!t) return ''
  const d = new Date(t)
  return Number.isNaN(d.getTime()) ? t : d.toLocaleString('zh-CN', { hour12: false, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function onDocClick(e: MouseEvent) {
  const el = (e.target as HTMLElement).closest('.notif-wrap')
  if (!el) notifOpen.value = false
}

onMounted(() => {
  updateDate()
  fetchUnread()
  pollTimer = window.setInterval(fetchUnread, 30000)
  document.addEventListener('click', onDocClick)
})
onUnmounted(() => {
  if (pollTimer) window.clearInterval(pollTimer)
  document.removeEventListener('click', onDocClick)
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
.sidebar-nav { flex: 1; padding: 12px 12px; overflow-y: auto; }
.nav-group { margin-bottom: 12px; }
.nav-group-title {
  font-size: 11px; color: var(--text-tertiary); letter-spacing: 0.2em;
  padding: 8px 16px 4px; font-weight: 600;
}
.nav-item {
  display: flex; align-items: center; gap: 12px;
  padding: 10px 16px; color: var(--text-secondary);
  text-decoration: none; border: none; transition: all 0.2s;
  letter-spacing: 0.05em; font-size: 15px;
  border-bottom: 1px solid transparent;
}
.nav-item:hover { color: var(--text-primary); background: var(--bg-secondary); border-bottom-color: transparent; }
.nav-item.active { color: var(--accent-vermilion); border-bottom-color: var(--accent-vermilion); }
.nav-item-disabled { color: var(--text-tertiary); cursor: default; opacity: 0.6; }
.nav-item-disabled:hover { background: transparent; color: var(--text-tertiary); }
.nav-badge {
  margin-left: auto; font-size: 10px; letter-spacing: 0.05em;
  color: var(--text-tertiary); border: 1px solid var(--border-light);
  border-radius: 2px; padding: 1px 5px;
}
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

/* 消息通知 */
.header-meta { display: flex; align-items: center; gap: 18px; }
.notif-wrap { position: relative; }
.notif-bell {
  position: relative; background: none; border: none; cursor: pointer;
  color: var(--text-secondary); padding: 6px; border-radius: 8px; display: inline-flex;
}
.notif-bell:hover { background: var(--bg-secondary, #f4f4f2); color: var(--text-primary); }
.notif-dot {
  position: absolute; top: -2px; right: -2px; min-width: 16px; height: 16px; padding: 0 4px;
  background: var(--accent-vermilion, #C23B22); color: #fff; font-size: 10px; line-height: 16px;
  border-radius: 8px; text-align: center; font-weight: 600;
}
.notif-panel {
  position: absolute; top: 40px; right: 0; width: 340px; max-height: 460px; overflow-y: auto;
  background: var(--bg-card, #fff); border: 1px solid var(--border-light); border-radius: 10px;
  box-shadow: 0 8px 28px rgba(0,0,0,0.12); z-index: 200;
}
.notif-head {
  display: flex; justify-content: space-between; align-items: center; padding: 12px 16px;
  border-bottom: 1px solid var(--border-light); font-weight: 600; font-size: 14px;
  position: sticky; top: 0; background: var(--bg-card, #fff);
}
.notif-head a { font-size: 12px; font-weight: 400; }
.notif-empty { padding: 32px; text-align: center; color: var(--text-tertiary); font-size: 13px; }
.notif-list { padding: 4px 0; }
.notif-item { padding: 12px 16px; cursor: pointer; border-bottom: 1px solid var(--border-light); }
.notif-item:hover { background: var(--bg-secondary, #f7f7f5); }
.notif-item.unread { background: rgba(194,59,34,0.04); }
.notif-item-title { font-size: 13px; font-weight: 600; color: var(--text-primary); display: flex; align-items: center; }
.notif-type { width: 7px; height: 7px; border-radius: 50%; margin-right: 7px; flex-shrink: 0; background: var(--text-tertiary); }
.notif-type.t-crawl { background: var(--info, #5A7B9A); }
.notif-type.t-moderation { background: var(--accent-vermilion, #C23B22); }
.notif-type.t-system { background: var(--accent-gold, #B8975A); }
.notif-item-body { font-size: 12px; color: var(--text-secondary); margin-top: 4px; line-height: 1.5; }
.notif-item-time { font-size: 11px; color: var(--text-tertiary); margin-top: 4px; }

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
  .mobile-brand { font-size: 16px; font-weight: 600; letter-spacing: 0.12em; }
  .content-header { padding: 18px 20px 12px; flex-wrap: wrap; gap: 10px; }
  .page-title { font-size: 20px; }
  .content-body { padding: 20px; }
  .notif-panel { width: calc(100vw - 32px); right: -8px; }
}
</style>
