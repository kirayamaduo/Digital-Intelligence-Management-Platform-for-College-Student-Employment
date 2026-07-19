<template>
  <div class="user-layout">
    <!-- 移动端遮罩 -->
    <div v-if="sidebarOpen" class="sidebar-overlay" @click="sidebarOpen = false"></div>
    <!-- 侧边栏 -->
    <aside class="sidebar" :class="{ open: sidebarOpen }">
      <div class="sidebar-brand">
        <h2 class="brand-title">智绘职路</h2>
        <p class="brand-subtitle">学生 · 求职工作台</p>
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
          >
            <span class="nav-icon" v-html="item.icon"></span>
            <span class="nav-label">{{ item.label }}</span>
            <span v-if="item.path === '/friends' && friendPending > 0" class="nav-dot">{{ friendPending > 99 ? '99+' : friendPending }}</span>
          </router-link>
        </div>
      </nav>
      <div class="sidebar-footer">
        <router-link to="/profile" class="profile-progress-card">
          <div class="profile-progress-head">
            <span>画像完整度</span>
            <strong>{{ profileCompletion }}%</strong>
          </div>
          <div class="progress-track">
            <div class="progress-fill" :style="{ width: profileCompletion + '%' }"></div>
          </div>
          <div class="profile-progress-tip">{{ profileTip }}</div>
        </router-link>
        <div class="user-info">
          <UserAvatar :src="authStore.user?.avatar" :name="authStore.user?.nickname || authStore.user?.username || '同'" :size="32" />
          <div style="display:flex;flex-direction:column;min-width:0;">
            <span class="user-name">{{ authStore.user?.nickname || authStore.user?.username || '同学' }}</span>
            <span class="user-role">普通用户</span>
          </div>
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
        <span class="mobile-brand">智绘职路 · 求职工作台</span>
      </div>
      <div class="content-header">
        <div>
          <h1 class="page-title">{{ pageTitle }}</h1>
          <div class="page-subtitle">{{ pageSubtitle }}</div>
        </div>
        <div class="header-meta">
          <button class="header-search" @click="openGlobalSearch" aria-label="全站智能搜索">
            <span class="search-icon">⌕</span>
            <span class="search-placeholder">搜索岗位、政策、简历、讨论</span>
            <kbd>⌘K</kbd>
          </button>
          <div class="header-actions">
            <router-link v-for="a in headerActions" :key="a.path" :to="a.path" class="header-action">
              <span>{{ a.icon }}</span>{{ a.label }}
            </router-link>
          </div>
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

    <div v-if="searchOpen" class="search-overlay" @click.self="closeGlobalSearch">
      <section class="search-panel" role="dialog" aria-modal="true" aria-label="全站智能搜索">
        <div class="search-head">
          <div class="search-input-wrap">
            <span>⌕</span>
            <input
              ref="searchInputRef"
              v-model="searchQuery"
              class="search-input"
              placeholder="搜索岗位、就业政策、知识库、讨论组、我的简历..."
              @keyup.enter="askSearchAssistant"
            />
          </div>
          <button class="btn btn-text btn-sm" @click="closeGlobalSearch">关闭</button>
        </div>

        <div v-if="!searchQuery.trim()" class="search-empty-guide">
          <p>输入一个目标、城市、政策名或技能关键词，平台会同时查岗位、政策、知识库、讨论组和你的个人内容。</p>
          <div class="search-samples">
            <button v-for="sample in searchSamples" :key="sample" @click="chooseSearchSample(sample)">{{ sample }}</button>
          </div>
        </div>

        <div v-else class="search-body">
          <div class="search-toolbar">
            <span>{{ searchLoading ? '检索中...' : `找到 ${searchResults.length} 条相关内容` }}</span>
            <button
              class="btn btn-primary btn-sm"
              :disabled="searchAiLoading || !searchQuery.trim()"
              @click="askSearchAssistant"
            >
              {{ searchAiLoading ? 'AI 正在总结...' : 'AI 总结搜索结果' }}
            </button>
          </div>

          <div v-if="searchError" class="search-state">{{ searchError }}</div>
          <div v-else-if="searchLoading" class="search-loading">
            <span></span><span></span><span></span>
          </div>
          <div v-else-if="!searchResults.length" class="search-state">
            没有匹配结果。换成城市、岗位、政策名称或技能关键词再试。
          </div>
          <div v-else class="search-results">
            <button
              v-for="item in searchResults"
              :key="`${item.type}-${item.id}`"
              class="search-result"
              @click="openSearchItem(item)"
            >
              <div class="search-result-main">
                <span class="search-type">{{ item.type_label }}</span>
                <strong>{{ item.title }}</strong>
              </div>
              <div v-if="item.subtitle" class="search-subtitle">{{ item.subtitle }}</div>
              <p v-if="item.summary">{{ item.summary }}</p>
            </button>
          </div>

          <div v-if="searchAnswer || searchAiLoading" class="search-ai-card">
            <div class="search-ai-title">搜索助手</div>
            <div v-if="searchAnswer" class="ai-markdown" v-html="renderSearchAnswer(searchAnswer)"></div>
            <div v-else class="search-ai-wait">正在基于站内结果生成回答...</div>
          </div>
        </div>
      </section>
    </div>

    <OnboardingWizard v-if="showOnboarding" @done="finishOnboarding" />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, nextTick, onMounted, onUnmounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import api from '../api'
import OnboardingWizard from '../components/OnboardingWizard.vue'
import UserAvatar from '../components/UserAvatar.vue'
import { renderAiMarkdown } from '../utils/markdown'
import { streamSse } from '../utils/stream'
import { computeCompleteness, nextProfileTip } from '../utils/profile'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

const currentDate = ref('')
const showOnboarding = ref(false)
const sidebarOpen = ref(false)

type SearchItem = {
  type: string
  type_label: string
  id: number
  title: string
  summary?: string
  subtitle?: string
  url?: string
  external_url?: string
}

const searchOpen = ref(false)
const searchQuery = ref('')
const searchLoading = ref(false)
const searchAiLoading = ref(false)
const searchError = ref('')
const searchAnswer = ref('')
const searchResults = ref<SearchItem[]>([])
const searchInputRef = ref<HTMLInputElement | null>(null)
const searchSamples = ['成都 Java 实习', '应届生就业补贴', '简历项目经历怎么写', '求职诈骗防范']
let searchTimer: number | undefined
let searchRunSeq = 0

// 移动端：切换路由后自动收起抽屉
watch(() => route.path, () => { sidebarOpen.value = false })

function openGlobalSearch() {
  searchOpen.value = true
  searchError.value = ''
  nextTick(() => searchInputRef.value?.focus())
  if (searchQuery.value.trim()) runGlobalSearch()
}

function closeGlobalSearch() {
  searchOpen.value = false
}

function chooseSearchSample(sample: string) {
  searchQuery.value = sample
  nextTick(() => searchInputRef.value?.focus())
}

watch(searchQuery, (q) => {
  searchAnswer.value = ''
  searchError.value = ''
  if (searchTimer) window.clearTimeout(searchTimer)
  if (!q.trim()) {
    searchResults.value = []
    searchLoading.value = false
    return
  }
  searchTimer = window.setTimeout(runGlobalSearch, 260)
})

async function runGlobalSearch() {
  const q = searchQuery.value.trim()
  if (!q) return
  const seq = ++searchRunSeq
  searchLoading.value = true
  searchError.value = ''
  try {
    const res: any = await api.get('/api/v1/search', { params: { q, limit: 24 } })
    if (seq !== searchRunSeq) return
    searchResults.value = res.data?.items || []
  } catch (err: any) {
    if (seq !== searchRunSeq) return
    searchResults.value = []
    searchError.value = err?.message || '搜索失败，请稍后再试'
  } finally {
    if (seq === searchRunSeq) searchLoading.value = false
  }
}

function openSearchItem(item: SearchItem) {
  closeGlobalSearch()
  if (item.external_url) {
    window.open(item.external_url, '_blank', 'noopener,noreferrer')
    return
  }
  if (item.url) router.push(item.url)
}

async function askSearchAssistant() {
  const question = searchQuery.value.trim()
  if (!question || searchAiLoading.value) return
  searchAiLoading.value = true
  searchAnswer.value = ''
  searchError.value = ''
  try {
    await streamSse('/api/v1/search/answer/stream', { question, limit: 12 }, {
      onSources: (data) => {
        if (Array.isArray(data?.items) && data.items.length) searchResults.value = data.items
      },
      onDelta: (text) => { searchAnswer.value += text },
      onError: (message) => { searchError.value = message },
    })
  } catch (err: any) {
    searchError.value = err?.message || 'AI 总结失败，请稍后再试'
  } finally {
    searchAiLoading.value = false
  }
}

function renderSearchAnswer(text: string) {
  return renderAiMarkdown(text)
}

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
  const key = onboardingKey(u.id)
  if (!localStorage.getItem(key)) {
    localStorage.setItem(key, '1')
    showOnboarding.value = true
    return
  }
  showOnboarding.value = false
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

type NavItem = { path: string; label: string; icon: string }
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
      { path: '/passport', label: '成长护照', icon: ic('<path d="M5 4.5h11a2 2 0 0 1 2 2v13H7a2 2 0 0 1-2-2z"/><path d="M8.5 9h6M8.5 13h4"/><path d="M15 4.5v15"/>') },
      // 个人画像：用户
      { path: '/profile', label: '个人画像', icon: ic('<circle cx="12" cy="8" r="3.4"/><path d="M5.5 20c0-3.4 2.9-5.6 6.5-5.6s6.5 2.2 6.5 5.6"/>') },
      { path: '/favorites', label: '我的收藏', icon: ic('<path d="M12 20.5l-1.1-1C6.5 15.2 3.5 12.4 3.5 8.9 3.5 6.3 5.5 4.2 8 4.2c1.4 0 2.7.7 3.5 1.7.8-1 2.1-1.7 3.5-1.7 2.5 0 4.5 2.1 4.5 4.7 0 3.5-3 6.3-7.5 10.6z"/>') },
    ],
  },
]

const currentPath = computed(() => route.path)

const headerActions = [
  { path: '/query', label: '问数据', icon: '⌁' },
  { path: '/resume', label: '改简历', icon: '✎' },
  { path: '/interview', label: '练面试', icon: '◈' },
]

const profileCompletion = computed(() => computeCompleteness(authStore.user))
const profileTip = computed(() => nextProfileTip(authStore.user))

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
  '/passport': ['成长护照', 'CareerLoop 成长证据 × 真实岗位市场验证'],
  '/profile': ['个人画像', '画像是推荐、问数与社交撮合的基础'],
  '/favorites': ['我的收藏', '收藏岗位与政策资讯 · 稍后查阅'],
}

const pageTitle = computed(() => titleMap[route.path]?.[0] || '智绘职路 · 求职工作台')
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

const friendPending = ref(0)
async function fetchFriendPending() {
  try {
    const res: any = await api.get('/api/v1/friends/pending-count')
    friendPending.value = res.data?.count || 0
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

function onGlobalKeydown(e: KeyboardEvent) {
  const key = e.key.toLowerCase()
  if ((e.metaKey || e.ctrlKey) && key === 'k') {
    e.preventDefault()
    openGlobalSearch()
    return
  }
  if (key === 'escape' && searchOpen.value) {
    e.preventDefault()
    closeGlobalSearch()
  }
}

onMounted(() => {
  updateDate()
  fetchUnread()
  fetchFriendPending()
  pollTimer = window.setInterval(() => { fetchUnread(); fetchFriendPending() }, 30000)
  document.addEventListener('click', onDocClick)
  document.addEventListener('keydown', onGlobalKeydown)
})
onUnmounted(() => {
  if (pollTimer) window.clearInterval(pollTimer)
  if (searchTimer) window.clearTimeout(searchTimer)
  document.removeEventListener('click', onDocClick)
  document.removeEventListener('keydown', onGlobalKeydown)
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
.nav-dot {
  margin-left: auto; min-width: 18px; height: 18px; padding: 0 5px;
  background: var(--accent-vermilion, #C23B22); color: #fff; font-size: 10px;
  line-height: 18px; border-radius: 9px; text-align: center; font-weight: 600;
}
.nav-icon { width: 20px; display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; }
.sidebar-footer { padding: 20px 24px; border-top: 1px solid var(--border-light); }
.profile-progress-card {
  display: block;
  padding: 12px;
  margin-bottom: 14px;
  border: 1px solid var(--border-light);
  background: var(--bg-secondary);
  color: var(--text-primary);
  transition: all .18s ease;
}
.profile-progress-card:hover {
  border-color: rgba(194, 59, 34, .36);
  background: var(--bg-tertiary);
}
.profile-progress-head {
  display: flex; justify-content: space-between; align-items: center;
  font-size: 12px; color: var(--text-secondary); letter-spacing: .04em;
}
.profile-progress-head strong {
  font-family: var(--font-serif); color: var(--accent-vermilion); font-size: 16px; line-height: 1;
}
.profile-progress-card .progress-track { margin: 8px 0; height: 6px; }
.profile-progress-tip { font-size: 11px; color: var(--text-tertiary); line-height: 1.6; }
.user-info { margin-bottom: 8px; display: flex; align-items: center; gap: 10px; }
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
.header-actions { display: flex; align-items: center; gap: 8px; }
.header-search {
  min-width: 280px;
  height: 36px;
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 0 10px 0 12px;
  border: 1px solid var(--border-light);
  background: linear-gradient(135deg, var(--bg-card), var(--bg-secondary));
  color: var(--text-tertiary);
  cursor: pointer;
  transition: all .18s ease;
  text-align: left;
}
.header-search:hover {
  border-color: rgba(194, 59, 34, .36);
  color: var(--text-primary);
  box-shadow: 0 10px 24px rgba(35, 31, 28, .08);
}
.header-search .search-icon { color: var(--accent-vermilion); font-size: 16px; }
.header-search .search-placeholder { flex: 1; font-size: 12px; letter-spacing: .03em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.header-search kbd {
  border: 1px solid var(--border-light);
  background: var(--bg-primary);
  color: var(--text-tertiary);
  padding: 2px 6px;
  font-size: 11px;
  font-family: inherit;
}
.header-action {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 10px;
  border: 1px solid var(--border-light);
  background: var(--bg-secondary);
  color: var(--text-secondary);
  font-size: 12px;
  letter-spacing: .04em;
  transition: all .18s ease;
}
.header-action:hover {
  color: var(--accent-vermilion);
  border-color: rgba(194, 59, 34, .34);
  background: var(--bg-primary);
}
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

/* 全站搜索 */
.search-overlay {
  position: fixed;
  inset: 0;
  z-index: 500;
  display: flex;
  justify-content: center;
  align-items: flex-start;
  padding: 72px 20px 24px;
  background: rgba(22, 20, 18, .42);
  backdrop-filter: blur(8px);
}
.search-panel {
  width: min(900px, 100%);
  max-height: calc(100vh - 104px);
  overflow: auto;
  background: var(--bg-card);
  border: 1px solid rgba(194, 59, 34, .18);
  box-shadow: 0 28px 80px rgba(35, 31, 28, .24);
}
.search-head {
  position: sticky;
  top: 0;
  z-index: 2;
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 16px;
  border-bottom: 1px solid var(--border-light);
  background: rgba(255, 255, 255, .92);
  backdrop-filter: blur(10px);
}
.search-input-wrap {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 14px;
  height: 46px;
  border: 1px solid var(--border-light);
  background: var(--bg-primary);
  color: var(--accent-vermilion);
}
.search-input {
  flex: 1;
  border: none;
  outline: none;
  background: transparent;
  color: var(--text-primary);
  font-size: 15px;
}
.search-empty-guide { padding: 22px 20px 24px; color: var(--text-secondary); line-height: 1.8; }
.search-empty-guide p { margin: 0 0 16px; }
.search-samples { display: flex; flex-wrap: wrap; gap: 10px; }
.search-samples button {
  border: 1px solid var(--border-light);
  background: var(--bg-secondary);
  color: var(--text-secondary);
  padding: 8px 12px;
  cursor: pointer;
  transition: all .18s ease;
}
.search-samples button:hover {
  color: var(--accent-vermilion);
  border-color: rgba(194, 59, 34, .34);
  background: var(--bg-primary);
}
.search-body { padding: 16px 20px 22px; }
.search-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-bottom: 14px;
  color: var(--text-tertiary);
  font-size: 13px;
}
.search-results { display: grid; gap: 10px; }
.search-result {
  width: 100%;
  text-align: left;
  border: 1px solid var(--border-light);
  background: var(--bg-primary);
  padding: 14px 16px;
  cursor: pointer;
  transition: all .18s ease;
}
.search-result:hover {
  transform: translateY(-1px);
  border-color: rgba(194, 59, 34, .34);
  box-shadow: 0 12px 28px rgba(35, 31, 28, .08);
}
.search-result-main { display: flex; align-items: center; gap: 10px; }
.search-result-main strong { color: var(--text-primary); font-size: 15px; font-weight: 600; }
.search-type {
  flex-shrink: 0;
  color: var(--accent-vermilion);
  background: rgba(194, 59, 34, .08);
  border: 1px solid rgba(194, 59, 34, .16);
  padding: 2px 7px;
  font-size: 12px;
}
.search-subtitle { margin-top: 7px; color: var(--text-tertiary); font-size: 12px; }
.search-result p {
  margin: 7px 0 0;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.65;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.search-ai-card {
  margin-top: 16px;
  padding: 16px;
  border: 1px solid rgba(184, 151, 90, .26);
  background: linear-gradient(135deg, rgba(184,151,90,.08), rgba(194,59,34,.05));
}
.search-ai-title {
  margin-bottom: 10px;
  color: var(--text-primary);
  font-weight: 600;
  letter-spacing: .06em;
}
.search-ai-wait,
.search-state {
  color: var(--text-tertiary);
  font-size: 13px;
  line-height: 1.8;
}
.search-state {
  padding: 28px;
  text-align: center;
  border: 1px dashed var(--border-light);
  background: var(--bg-secondary);
}
.search-loading {
  display: flex;
  gap: 8px;
  justify-content: center;
  padding: 34px;
}
.search-loading span {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--accent-vermilion);
  animation: searchPulse 1s infinite ease-in-out;
}
.search-loading span:nth-child(2) { animation-delay: .12s; }
.search-loading span:nth-child(3) { animation-delay: .24s; }
@keyframes searchPulse {
  0%, 80%, 100% { transform: scale(.7); opacity: .35; }
  40% { transform: scale(1); opacity: 1; }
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
  .mobile-brand { font-size: 16px; font-weight: 600; letter-spacing: 0.12em; }
  .content-header { padding: 18px 20px 12px; flex-wrap: wrap; gap: 10px; }
  .page-title { font-size: 20px; }
  .content-body { padding: 20px; }
  .header-actions { display: none; }
  .header-search { min-width: 0; width: 100%; order: 3; }
  .header-search .search-placeholder { max-width: none; }
  .notif-panel { width: calc(100vw - 32px); right: -8px; }
  .search-overlay { padding: 54px 12px 16px; }
  .search-panel { max-height: calc(100vh - 70px); }
  .search-head { align-items: stretch; }
  .search-toolbar { align-items: flex-start; flex-direction: column; }
}
</style>
