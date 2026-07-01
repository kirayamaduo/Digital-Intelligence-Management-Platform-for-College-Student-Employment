<template>
  <div>
    <section class="experience-hero">
      <div>
        <div class="hero-kicker">CAREER WORKBENCH</div>
        <h2 class="hero-title">{{ heroName }}，今天先推进一个关键动作</h2>
        <p class="hero-copy">
          平台会把岗位资讯、画像推荐、简历优化、模拟面试和 AI 问数串成一条求职路径。你不需要从一堆菜单里猜下一步，按当前状态继续做就行。
        </p>
        <div class="hero-actions">
          <router-link to="/resume" class="btn btn-primary">优化简历</router-link>
          <router-link to="/assessment" class="btn">职业测评</router-link>
          <router-link to="/interview" class="btn">模拟面试</router-link>
          <router-link to="/query" class="btn">问就业数据</router-link>
        </div>
      </div>
      <div class="hero-panel">
        <div class="hero-panel-title">你的求职状态</div>
        <div class="check-list">
          <div v-for="item in profileChecklist" :key="item.label" class="check-row" :class="{ done: item.done }">
            <span class="check-dot">{{ item.done ? '✓' : '·' }}</span>
            <span>{{ item.label }}</span>
          </div>
        </div>
        <div class="progress-track" style="margin-top:14px;">
          <div class="progress-fill" :style="{ width: profileCompletion + '%' }"></div>
        </div>
        <div class="muted" style="font-size:12px;margin-top:8px;">画像完整度 {{ profileCompletion }}% · {{ profileHint || '完善画像后会获得更准推荐' }}</div>
      </div>
    </section>

    <section class="copilot-card card">
      <div class="copilot-main">
        <div class="readiness-ring" :style="readinessStyle">
          <div class="readiness-inner">
            <strong>{{ copilot.readiness_score ?? profileCompletion }}</strong>
            <span>准备度</span>
          </div>
        </div>
        <div class="copilot-copy">
          <div class="hero-kicker">CAREER COPILOT</div>
          <h3>你的求职闭环驾驶舱</h3>
          <p>
            系统会把画像、简历、岗位、投递、面试和 Offer 阶段串成一条路径。当前最应该做的是：
            <b>{{ primaryAction?.title || '先补齐个人画像' }}</b>
          </p>
          <div class="journey-line">
            <div v-for="step in journeySteps" :key="step.key" class="journey-step" :class="{ done: step.done }">
              <span>{{ step.done ? '✓' : '·' }}</span>
              <strong>{{ step.label }}</strong>
              <small>{{ step.status }}</small>
            </div>
          </div>
        </div>
      </div>
      <div class="copilot-plan">
        <div class="row" style="justify-content:space-between;align-items:center;">
          <span class="card-title">今日行动计划</span>
          <button class="btn btn-primary btn-sm" @click="generateCareerPlan" :disabled="planLoading">
            {{ planLoading ? '生成中…' : 'AI 生成计划' }}
          </button>
        </div>
        <div v-if="planText" class="ai-markdown plan-box" v-html="renderPlan(planText)"></div>
        <div v-else class="plan-box muted">
          {{ planLoading ? 'Career Copilot 正在读取你的求职状态…' : '点击生成，AI 会基于当前求职进度给出今天 3 步以内的行动计划。' }}
        </div>
        <div v-if="planError" class="muted" style="color:var(--danger);font-size:12px;margin-top:6px;">{{ planError }}</div>
      </div>
    </section>

    <div class="action-grid">
      <router-link v-for="a in nextActions" :key="a.to" :to="a.to" class="quick-action">
        <div class="quick-action-top">
          <span class="quick-action-icon">{{ a.icon }}</span>
          <span class="quick-action-meta">{{ a.meta }}</span>
        </div>
        <div class="quick-action-title">{{ a.title }}</div>
        <div class="quick-action-copy">{{ a.copy }}</div>
      </router-link>
    </div>

    <div v-if="recommendedJobs.length" class="card">
      <div class="card-header">
        <span class="card-title">岗位雷达</span>
        <span class="tag tag-info">按画像和进度推荐</span>
      </div>
      <div class="job-radar">
        <button v-for="job in recommendedJobs" :key="job.id" class="radar-job" @click="router.push(`/jobs/${job.id}`)">
          <div class="radar-title">{{ job.title }}</div>
          <div class="muted" style="font-size:12px;">{{ job.company }} · {{ job.city || '城市不限' }}</div>
          <div class="row" style="gap:6px;margin-top:8px;flex-wrap:wrap;">
            <span v-if="job.category" class="tag">{{ job.category }}</span>
            <span v-if="job.salary" class="tag tag-info">{{ job.salary }}</span>
          </div>
        </button>
      </div>
    </div>

    <!-- 概览指标 -->
    <div class="stat-grid">
      <div class="card stat-card"><div class="stat-value">{{ overview.total_jobs ?? '-' }}</div><div class="stat-label">在库岗位</div></div>
      <div class="card stat-card"><div class="stat-value">{{ overview.total_articles ?? '-' }}</div><div class="stat-label">政策资讯</div></div>
      <div class="card stat-card"><div class="stat-value">{{ overview.active_agents ?? '-' }}</div><div class="stat-label">数字员工</div></div>
      <div class="card stat-card"><div class="stat-value">{{ overview.active_rooms ?? '-' }}</div><div class="stat-label">活跃讨论群</div></div>
    </div>

    <!-- 信息流 -->
    <div class="card">
      <div class="feed-tabs">
        <button class="feed-tab" :class="{ active: cat === 'job' }" @click="switchCat('job')">岗位信息</button>
        <button class="feed-tab" :class="{ active: cat === 'article' }" @click="switchCat('article')">政策资讯</button>
      </div>

      <div class="toolbar">
        <div class="row" style="flex-wrap:wrap;gap:8px;">
          <input v-model="keyword" class="form-input" style="width:200px;" placeholder="搜索关键词…" @keyup.enter="firstPage" />
          <template v-if="cat === 'job'">
            <select v-model="province" class="form-input" style="width:120px;" @change="onProvinceChange">
              <option value="">全部省份</option>
              <option v-for="r in filters.regions" :key="r.province" :value="r.province">{{ r.province }}</option>
            </select>
            <select v-model="city" class="form-input" style="width:110px;" @change="onCityChange" :disabled="!province && !cityOptions.length">
              <option value="">全部城市</option>
              <option v-for="c in cityOptions" :key="c.name" :value="c.name">{{ c.name }}<template v-if="c.job_count"> ({{ c.job_count }})</template></option>
            </select>
            <select v-model="district" class="form-input" style="width:120px;" @change="firstPage" :disabled="!city">
              <option value="">全部区县</option>
              <option v-for="d in districtOptions" :key="d" :value="d">{{ d }}</option>
            </select>
            <select v-model="category" class="form-input" style="width:120px;" @change="firstPage">
              <option value="">全部类别</option>
              <option v-for="c in filters.categories" :key="c" :value="c">{{ c }}</option>
            </select>
            <select v-model="salaryMin" class="form-input" style="width:130px;" @change="firstPage">
              <option :value="''">薪资不限</option>
              <option :value="10">10K 以上</option>
              <option :value="20">20K 以上</option>
              <option :value="30">30K 以上</option>
              <option :value="40">40K 以上</option>
            </select>
            <select v-model="sort" class="form-input" style="width:120px;" @change="firstPage">
              <option value="latest">最新发布</option>
              <option value="salary_desc">薪资优先</option>
            </select>
          </template>
          <button class="btn btn-sm" @click="firstPage">搜索</button>
          <button v-if="hasFilters" class="btn btn-text btn-sm" @click="clearFilters">清空条件</button>
        </div>
        <span class="toolbar-hint" v-if="profileHint">已结合你的画像「{{ profileHint }}」</span>
      </div>

      <div v-if="!loading && total" class="muted" style="font-size:13px;margin:4px 2px 12px;">
        共 <b>{{ total }}</b> 条结果<span v-if="totalPages > 1"> · 共 {{ totalPages }} 页</span>
      </div>

      <div v-if="loading" class="loading-stack">
        <div class="skeleton-card"></div>
        <div class="skeleton-card"></div>
        <div class="skeleton-card"></div>
      </div>
      <div v-else-if="!items.length" class="state-panel">
        <div class="state-icon">空</div>
        <div class="state-title">没有匹配内容</div>
        <div class="state-copy">可以放宽筛选条件，或去个人画像里申请采集你关注的网站。</div>
        <div class="hero-actions" style="justify-content:center;">
          <button class="btn btn-sm" @click="clearFilters">放宽筛选</button>
          <router-link to="/profile" class="btn btn-primary btn-sm">提交采集申请</router-link>
        </div>
      </div>

      <div v-else class="feed-list">
        <div v-for="it in items" :key="it.id" class="feed-item">
          <button
            class="feed-fav"
            :class="{ on: isFav(it.id) }"
            @click.stop="toggleFav(it.id)"
            :title="isFav(it.id) ? '取消收藏' : '收藏'"
          >{{ isFav(it.id) ? '★' : '☆' }}</button>
          <div class="feed-body" @click="openSource(it)">
            <div class="feed-item-title">{{ it.title }}</div>
            <div class="feed-item-summary">{{ summaryOf(it) }}</div>
            <div class="feed-item-meta">
              <span><span class="status-dot"></span>{{ it.source || (cat === 'job' ? it.company : '来源未知') }}</span>
              <span>{{ it.publish_date || '' }}</span>
              <template v-if="cat === 'job'">
                <span v-if="it.city" class="tag">{{ locationOf(it) }}</span>
                <span v-if="it.category" class="tag">{{ it.category }}</span>
                <span v-if="salaryOf(it)" class="tag">{{ salaryOf(it) }}</span>
              </template>
              <template v-else>
                <span v-for="t in (it.tags || []).slice(0,3)" :key="t" class="tag">{{ t }}</span>
                <span v-if="hasArticleLink(it)" class="tag tag-info">原文 ↗</span>
                <span v-else class="tag" style="opacity:.6;">暂无原文链接</span>
              </template>
            </div>
          </div>
          <div v-if="cat === 'job'" class="feed-apply">
            <router-link
              v-if="isApplied(it.id)"
              to="/applications"
              class="btn btn-sm tag-success"
              style="text-decoration:none;"
              @click.stop
            >已投递 · 看进度</router-link>
            <button
              v-else
              class="btn btn-sm btn-primary"
              :disabled="applyingId === it.id"
              @click.stop="quickApply(it.id)"
            >{{ applyingId === it.id ? '加入中…' : '加入投递' }}</button>
          </div>
        </div>
      </div>

      <div v-if="items.length" class="row" style="justify-content:center;margin-top:20px;">
        <button class="btn btn-sm" :disabled="page <= 1" @click="changePage(-1)">上一页</button>
        <span class="muted" style="font-size:13px;">第 {{ page }} / {{ totalPages }} 页</span>
        <button class="btn btn-sm" :disabled="page * pageSize >= total" @click="changePage(1)">下一页</button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../../api'
import { useAuthStore } from '../../stores/auth'
import { renderAiMarkdown } from '../../utils/markdown'
import { streamSse } from '../../utils/stream'

const authStore = useAuthStore()
const route = useRoute()
const router = useRouter()

const overview = ref<any>({})
const copilot = ref<any>({})
const copilotLoading = ref(false)
const planText = ref('')
const planLoading = ref(false)
const planError = ref('')
const cat = ref<'job' | 'article'>('job')
const items = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 10
const keyword = ref('')
const province = ref('')
const city = ref('')
const district = ref('')
const category = ref('')
const salaryMin = ref<number | ''>('')
const sort = ref('latest')
type RegionCity = { name: string; job_count: number; districts: string[] }
type Region = { province: string; cities: RegionCity[] }
const filters = ref<{ regions: Region[]; categories: string[] }>({ regions: [], categories: [] })

const cityOptions = computed(() => {
  if (!province.value) {
    return filters.value.regions.flatMap(r => r.cities)
  }
  return filters.value.regions.find(r => r.province === province.value)?.cities || []
})
const districtOptions = computed(() => {
  if (!city.value) return []
  const c = cityOptions.value.find(x => x.name === city.value)
  return c?.districts || []
})
const loading = ref(false)
const favIds = ref<Set<number>>(new Set())
const appliedIds = ref<Set<number>>(new Set())
const applyingId = ref<number | null>(null)

const heroName = computed(() => authStore.user?.nickname || authStore.user?.username || '同学')
const profileHint = computed(() => {
  const u: any = authStore.user || {}
  return [u.target_position, u.target_city].filter(Boolean).join(' · ')
})
const profileChecklist = computed(() => {
  const u: any = authStore.user || {}
  const skills = Array.isArray(u.skills) ? u.skills : []
  return [
    { label: u.target_position ? `目标岗位：${u.target_position}` : '填写目标岗位', done: !!u.target_position },
    { label: u.target_city ? `意向城市：${u.target_city}` : '填写意向城市', done: !!u.target_city },
    { label: skills.length ? `技能标签：${skills.slice(0, 3).join('、')}` : '补充技能标签', done: skills.length > 0 },
    { label: u.current_stage ? `当前阶段：${u.current_stage}` : '选择当前求职阶段', done: !!u.current_stage },
  ]
})
const profileCompletion = computed(() => Math.round((profileChecklist.value.filter(i => i.done).length / profileChecklist.value.length) * 100))
const hasFilters = computed(() => !!(keyword.value || province.value || city.value || district.value || category.value || salaryMin.value !== '' || sort.value !== 'latest'))
const totalPages = computed(() => Math.max(1, Math.ceil((total.value || 0) / pageSize)))
const journeySteps = computed(() => copilot.value?.journey?.length ? copilot.value.journey : [
  { key: 'assessment', label: '测评', done: false, status: '待定位' },
  { key: 'profile', label: '画像', done: profileCompletion.value >= 100, status: `${profileCompletion.value}%` },
  { key: 'resume', label: '简历', done: false, status: '待创建' },
  { key: 'job', label: '岗位', done: false, status: '待选择' },
  { key: 'apply', label: '投递', done: false, status: '未开始' },
  { key: 'interview', label: '面试', done: false, status: '待训练' },
  { key: 'offer', label: 'Offer', done: false, status: '0 个' },
])
const recommendedJobs = computed(() => copilot.value?.recommended_jobs || [])
const primaryAction = computed(() => nextActions.value[0])
const readinessStyle = computed(() => {
  const score = Number(copilot.value?.readiness_score ?? profileCompletion.value)
  const color = score >= 80 ? 'var(--success)' : score >= 55 ? 'var(--accent-gold)' : 'var(--accent-vermilion)'
  return { background: `conic-gradient(${color} ${score * 3.6}deg, var(--border-light) 0deg)` }
})
const nextActions = computed(() => [
  ...(copilot.value?.next_actions?.length ? copilot.value.next_actions.map((a: any) => ({
    to: a.to || '/home',
    icon: iconOfAction(a.type),
    title: a.title,
    copy: a.reason,
    meta: a.priority || '建议',
  })) : []),
  ...(!copilot.value?.next_actions?.length ? [
    {
      to: '/profile',
      icon: '像',
      title: profileCompletion.value >= 100 ? '画像已就绪' : '完善个人画像',
      copy: profileCompletion.value >= 100 ? '推荐、问数和社交撮合已经有基础上下文。' : '补齐岗位、城市、技能，后续所有智能服务都会更准。',
      meta: `${profileCompletion.value}%`,
    },
    { to: '/resume', icon: '历', title: '让 AI 改简历', copy: '把经历整理成岗位能看懂的表达，并给出匹配评分。', meta: '高收益' },
    { to: '/interview', icon: '面', title: '来一场模拟面试', copy: '三位面试官轮流追问，结束后生成能力维度报告。', meta: '练习' },
    { to: '/recommend', icon: '群', title: '找同学和讨论组', copy: '基于画像相似度找到同行者，降低信息差。', meta: '连接' },
  ] : []),
].slice(0, 4))

function iconOfAction(type: string) {
  const map: Record<string, string> = {
    profile: '像',
    resume: '历',
    job: '岗',
    apply: '投',
    interview: '面',
    assessment: '测',
    recommend: '群',
  }
  return map[type] || '行'
}

function summaryOf(it: any) {
  if (cat.value === 'article') return it.summary || '（暂无摘要）'
  const parts = [it.education, it.experience].filter(Boolean).join(' / ')
  return parts || '点击查看岗位详情'
}
function locationOf(it: any) {
  if (it.district && it.city) return `${it.city} · ${it.district}`
  return it.city || ''
}
function salaryOf(it: any) {
  if (it.salary_min || it.salary_max) {
    const min = it.salary_min ? Math.round(it.salary_min) : ''
    const max = it.salary_max ? Math.round(it.salary_max) : ''
    return `${min}${min && max ? '-' : ''}${max}K`
  }
  return ''
}
function hasArticleLink(it: any): boolean {
  const url = (it?.source_url || '').toString().trim()
  return /^https?:\/\//i.test(url)
}

function openSource(it: any) {
  if (cat.value === 'job') {
    router.push(`/jobs/${it.id}`)
  } else if (hasArticleLink(it)) {
    window.open(it.source_url, '_blank', 'noopener')
  }
}

function isFav(id: number) {
  return favIds.value.has(id)
}

async function loadFavIds() {
  try {
    const res: any = await api.get('/api/v1/favorites/ids', { params: { target_type: cat.value } })
    favIds.value = new Set(res.data || [])
  } catch {
    favIds.value = new Set()
  }
}

function isApplied(id: number) {
  return appliedIds.value.has(id)
}

async function loadAppliedIds() {
  try {
    const res: any = await api.get('/api/v1/applications')
    const list = res.data || []
    appliedIds.value = new Set(list.map((a: any) => a.job_id))
  } catch {
    appliedIds.value = new Set()
  }
}

async function quickApply(id: number) {
  if (applyingId.value) return
  applyingId.value = id
  try {
    const res: any = await api.post('/api/v1/applications', {
      job_id: id,
      status: 'saved',
    })
    if (res.code === 200 || res.code === 400) {
      appliedIds.value.add(id)
      appliedIds.value = new Set(appliedIds.value)
    }
  } catch { /* ignore */ } finally {
    applyingId.value = null
  }
}

async function toggleFav(id: number) {
  try {
    const res: any = await api.post('/api/v1/favorites/toggle', {
      target_type: cat.value,
      target_id: id,
    })
    if (res.code !== 200) return
    if (res.data?.favorited) favIds.value.add(id)
    else favIds.value.delete(id)
    favIds.value = new Set(favIds.value)
  } catch { /* ignore */ }
}

async function reload() {
  loading.value = true
  try {
    const path = cat.value === 'job' ? '/api/v1/portal/jobs' : '/api/v1/portal/articles'
    const params: any = { page: page.value, page_size: pageSize }
    if (keyword.value) params.keyword = keyword.value
    if (cat.value === 'job') {
      if (province.value) params.province = province.value
      if (city.value) params.city = city.value
      if (district.value) params.district = district.value
      if (category.value) params.category = category.value
      if (salaryMin.value !== '') params.salary_min = salaryMin.value
      params.sort = sort.value
    }
    const res: any = await api.get(path, { params })
    items.value = res.data?.items || []
    total.value = res.data?.total || 0
  } catch {
    items.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
  loadFavIds()
  if (cat.value === 'job') loadAppliedIds()
}

function firstPage() {
  page.value = 1
  reload()
}

function switchCat(c: 'job' | 'article') {
  cat.value = c
  page.value = 1
  keyword.value = ''
  province.value = ''
  city.value = ''
  district.value = ''
  category.value = ''
  salaryMin.value = ''
  sort.value = 'latest'
  reload()
}

function onProvinceChange() {
  city.value = ''
  district.value = ''
  firstPage()
}
function onCityChange() {
  district.value = ''
  firstPage()
}
function clearFilters() {
  keyword.value = ''
  province.value = ''
  city.value = ''
  district.value = ''
  category.value = ''
  salaryMin.value = ''
  sort.value = 'latest'
  firstPage()
}

async function fetchFilters() {
  try {
    const res: any = await api.get('/api/v1/portal/job-filters')
    filters.value = { regions: res.data?.regions || [], categories: res.data?.categories || [] }
  } catch { /* ignore */ }
}
function changePage(delta: number) {
  page.value += delta
  reload()
}

async function fetchOverview() {
  try {
    const res: any = await api.get('/api/v1/portal/overview')
    overview.value = res.data || {}
  } catch { overview.value = {} }
}

async function fetchCopilot() {
  copilotLoading.value = true
  try {
    const res: any = await api.get('/api/v1/career/copilot')
    copilot.value = res.data || {}
  } catch {
    copilot.value = {}
  } finally {
    copilotLoading.value = false
  }
}

async function generateCareerPlan() {
  if (planLoading.value) return
  planText.value = ''
  planError.value = ''
  planLoading.value = true
  try {
    await streamSse('/api/v1/career/plan/stream', { focus: profileHint.value }, {
      onSources: (data) => { if (data?.readiness_score !== undefined) copilot.value = data },
      onEvent: (event, data) => { if (event === 'snapshot' && data?.readiness_score !== undefined) copilot.value = data },
      onDelta: (text) => { planText.value += text },
      onError: (message) => { planError.value = message },
    })
  } catch (e: any) {
    // 已有内容说明只是尾部连接中断，不打扰用户；否则给出中文提示
    if (!planText.value) {
      const raw = String(e?.message || '')
      planError.value = /load failed|network|fetch|failed to fetch/i.test(raw)
        ? '网络连接中断，请稍后重试'
        : (raw || '生成失败，请稍后再试')
    }
  } finally {
    planLoading.value = false
  }
}

function renderPlan(text: string) {
  return renderAiMarkdown(text)
}

onMounted(() => {
  if (route.query.keyword) keyword.value = String(route.query.keyword)
  fetchOverview()
  fetchFilters()
  fetchCopilot()
  reload()
})
</script>

<style scoped>
.copilot-card {
  display: grid;
  grid-template-columns: minmax(0, 1.25fr) minmax(320px, .75fr);
  gap: 22px;
  align-items: stretch;
}
.copilot-main { display: flex; gap: 22px; align-items: center; min-width: 0; }
.readiness-ring {
  position: relative;
  flex: 0 0 116px;
  width: 116px;
  height: 116px;
  border-radius: 50%;
  display: grid;
  place-items: center;
}
.readiness-ring::before {
  content: '';
  position: absolute;
  width: 86px;
  height: 86px;
  border-radius: 50%;
  background: var(--bg-card);
}
.readiness-inner { position: relative; z-index: 1; text-align: center; }
.readiness-inner strong { display: block; font-size: 30px; line-height: 1; color: var(--text-primary); }
.readiness-inner span { display: block; margin-top: 4px; font-size: 12px; color: var(--text-tertiary); }
.copilot-copy { flex: 1; min-width: 0; }
.copilot-copy h3 { margin: 4px 0 8px; font-family: var(--font-serif); font-size: 22px; }
.copilot-copy p { margin: 0; color: var(--text-secondary); line-height: 1.75; }
.journey-line { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 8px; margin-top: 16px; }
.journey-step {
  min-width: 0;
  padding: 10px 8px;
  border: 1px solid var(--border-light);
  background: var(--bg-secondary);
  color: var(--text-tertiary);
  overflow: hidden;
}
.journey-step.done {
  border-color: rgba(63, 132, 91, .28);
  background: rgba(63, 132, 91, .08);
  color: var(--text-primary);
}
.journey-step span { color: var(--accent-vermilion); margin-right: 4px; }
.journey-step strong { font-size: 13px; }
.journey-step small { display: block; margin-top: 4px; font-size: 11px; color: var(--text-tertiary); }
.copilot-plan {
  padding: 16px;
  border: 1px solid rgba(184, 151, 90, .28);
  background: linear-gradient(135deg, rgba(184,151,90,.08), rgba(194,59,34,.04));
}
.plan-box {
  min-height: 118px;
  max-height: min(360px, calc(100vh - 360px));
  margin-top: 12px;
  padding: 12px;
  border: 1px solid var(--border-light);
  background: var(--bg-primary);
  line-height: 1.75;
  font-size: 13px;
  overflow-y: auto;
  overscroll-behavior: contain;
}
.feed-apply { flex-shrink: 0; align-self: center; }
.job-radar { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
.radar-job {
  text-align: left;
  padding: 14px;
  border: 1px solid var(--border-light);
  background: var(--bg-primary);
  cursor: pointer;
  transition: all .18s ease;
}
.radar-job:hover {
  transform: translateY(-1px);
  border-color: rgba(194, 59, 34, .34);
  box-shadow: 0 12px 24px rgba(35,31,28,.08);
}
.radar-title { font-weight: 600; margin-bottom: 6px; color: var(--text-primary); }
@media (max-width: 960px) {
  .copilot-card { grid-template-columns: 1fr; }
  .journey-line { grid-template-columns: repeat(3, 1fr); }
}
@media (max-width: 640px) {
  .copilot-main { flex-direction: column; align-items: flex-start; }
  .journey-line { grid-template-columns: repeat(2, 1fr); }
}
</style>
