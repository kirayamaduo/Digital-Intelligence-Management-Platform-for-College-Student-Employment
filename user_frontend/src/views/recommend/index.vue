<template>
  <div>
    <section class="experience-hero">
      <div>
        <div class="hero-kicker">MATCHING HUB</div>
        <h2 class="hero-title">找到方向相近的人和群</h2>
        <p class="hero-copy" v-if="profileText">
          当前基于你的画像「{{ profileText }}」计算相似度。推荐结果不是简单列表，而是为了帮你进入更相关的求职信息流。
        </p>
        <p class="hero-copy" v-else>
          先完善专业、意向城市和目标岗位，系统才能判断你更适合哪些同学和讨论组。
        </p>
        <div class="hero-actions">
          <router-link to="/profile" class="btn" :class="{ 'btn-primary': !profileText }">完善画像</router-link>
          <router-link to="/chat" class="btn btn-primary">进入讨论区</router-link>
        </div>
      </div>
      <div class="hero-panel">
        <div class="hero-panel-title">推荐依据</div>
        <div class="check-list">
          <div class="check-row" :class="{ done: !!authStore.user?.major }"><span class="check-dot">{{ authStore.user?.major ? '✓' : '·' }}</span><span>专业方向</span></div>
          <div class="check-row" :class="{ done: !!authStore.user?.target_city }"><span class="check-dot">{{ authStore.user?.target_city ? '✓' : '·' }}</span><span>意向城市</span></div>
          <div class="check-row" :class="{ done: !!authStore.user?.target_position }"><span class="check-dot">{{ authStore.user?.target_position ? '✓' : '·' }}</span><span>目标岗位</span></div>
        </div>
      </div>
    </section>

    <!-- 技能缺口雷达 -->
    <div v-if="gap && (gap.top_demanded?.length || gap.gap?.length)" class="card gap-card">
      <div class="card-header">
        <span class="card-title">技能缺口雷达</span>
        <span class="tag tag-info">
          {{ gap.scoped_to_direction ? `目标方向 · ${gap.direction}` : '全站热门' }} · 分析 {{ gap.analyzed_jobs }} 个岗位
        </span>
      </div>
      <div class="gap-body">
        <div class="gap-ring-wrap">
          <div class="gap-ring" :style="gapRingStyle">
            <div class="gap-num">{{ gap.coverage }}<span style="font-size:14px;">%</span></div>
            <div class="gap-cap">技能覆盖率</div>
          </div>
          <div class="muted" style="font-size:12px;text-align:center;margin-top:6px;">
            你已具备市场需求技能的比例
          </div>
        </div>
        <div style="flex:1;min-width:0;">
          <div class="gap-block" v-if="topGap.length">
            <div class="skill-label" style="color:var(--danger);">最该补齐（按岗位需求热度）</div>
            <span v-for="g in topGap" :key="'g'+g.skill" class="tag tag-danger gap-tag">
              {{ g.skill }}<i class="gap-count">{{ g.count }}</i>
            </span>
          </div>
          <div class="gap-block" v-if="haveSkills.length">
            <div class="skill-label" style="color:var(--success);">你已具备</div>
            <span v-for="g in haveSkills" :key="'h'+g.skill" class="tag tag-success gap-tag">
              {{ g.skill }}<i class="gap-count">{{ g.count }}</i>
            </span>
          </div>
          <div class="hero-actions" style="margin-top:12px;">
            <router-link to="/profile" class="btn btn-sm">更新我的技能</router-link>
            <button class="btn btn-sm btn-primary" @click="genLearningPath" :disabled="pathLoading">
              {{ pathLoading ? '生成中…' : (pathText ? '重新生成学习路径' : '生成技能提升路径') }}
            </button>
          </div>
        </div>
      </div>
      <div v-if="pathText || pathLoading" class="path-area">
        <div class="skill-label" style="color:var(--accent-vermilion);">AI 技能提升路径</div>
        <div class="path-scroll">
          <div v-if="pathText" class="ai-markdown" v-html="pathHtml"></div>
          <div v-else class="muted" style="font-size:13px;">正在基于你的技能缺口生成分阶段学习计划…</div>
        </div>
      </div>
    </div>

    <!-- 为你推荐的岗位（人岗匹配 + 技能缺口） -->
    <h3 class="section-title">为你推荐的岗位 · 人岗匹配</h3>
    <div v-if="loadingJobs" class="loading-stack"><div class="skeleton-card"></div><div class="skeleton-card"></div></div>
    <div v-else-if="!jobs.length" class="state-panel">
      <div class="state-icon">岗</div>
      <div class="state-title">暂无匹配岗位</div>
      <div class="state-copy">完善目标岗位、意向城市和技能标签后，系统会按适配度为你排序岗位并给出技能缺口。</div>
      <div class="hero-actions" style="justify-content:center;">
        <router-link to="/profile" class="btn btn-sm">完善画像</router-link>
        <router-link to="/home" class="btn btn-primary btn-sm">去浏览岗位</router-link>
      </div>
    </div>
    <div v-else class="agent-grid" style="margin-bottom:32px;">
      <div v-for="j in jobs" :key="j.id" class="match-card">
        <div class="row" style="justify-content:space-between;align-items:flex-start;">
          <div style="min-width:0;">
            <div style="font-weight:600;font-size:16px;font-family:var(--font-serif);cursor:pointer;" @click="goJob(j)">{{ j.title }}</div>
            <div class="muted" style="font-size:12px;margin-top:4px;">
              {{ [j.company, j.city].filter(Boolean).join(' · ') || '—' }}
              <span v-if="salaryText(j)" style="color:var(--accent-vermilion);margin-left:6px;">{{ salaryText(j) }}</span>
            </div>
          </div>
          <div style="text-align:right;">
            <div class="match-score" :class="scoreClass(j.match_score)">{{ j.match_score }}</div>
            <div class="muted" style="font-size:11px;">适配分</div>
          </div>
        </div>
        <div class="muted" style="font-size:13px;">{{ j.reason }}</div>
        <div v-if="j.matched_skills?.length">
          <div class="skill-label" style="color:var(--success);">已具备</div>
          <span v-for="s in j.matched_skills" :key="'m'+s" class="tag tag-success" style="margin:3px;">{{ s }}</span>
        </div>
        <div v-if="j.missing_skills?.length">
          <div class="skill-label" style="color:var(--danger);">技能缺口</div>
          <span v-for="s in j.missing_skills" :key="'x'+s" class="tag tag-danger" style="margin:3px;">{{ s }}</span>
        </div>
        <div class="row" style="justify-content:flex-end;gap:8px;">
          <button class="btn btn-sm" @click="goJob(j)">查看详情</button>
          <button class="btn btn-sm btn-primary" @click="trackJob(j)" :disabled="trackLoading === j.id">
            {{ trackLoading === j.id ? '添加中…' : (j._tracked ? '已加入' : '加入追踪') }}
          </button>
        </div>
      </div>
    </div>

    <!-- 推荐同学 -->
    <h3 class="section-title">相似画像 · 推荐同学</h3>
    <div v-if="loadingUsers" class="loading-stack"><div class="skeleton-card"></div><div class="skeleton-card"></div></div>
    <div v-else-if="!users.length" class="state-panel">
      <div class="state-icon">友</div>
      <div class="state-title">暂无推荐同学</div>
      <div class="state-copy">完善画像后更容易匹配到方向相近的同学；也可以先去讨论区加入公开群。</div>
      <div class="hero-actions" style="justify-content:center;">
        <router-link to="/profile" class="btn btn-sm">完善画像</router-link>
        <router-link to="/chat" class="btn btn-primary btn-sm">去讨论区</router-link>
      </div>
    </div>
    <div v-else class="agent-grid" style="margin-bottom:32px;">
      <div v-for="u in users" :key="u.id" class="match-card">
        <div class="row" style="justify-content:space-between;align-items:flex-start;">
          <div class="row">
            <UserAvatar :src="u.avatar" :name="u.nickname || u.username || '同'" :size="40" />
            <div>
              <div style="font-weight:600;">{{ u.nickname || u.username }}</div>
              <div class="muted" style="font-size:12px;">{{ [u.major, u.target_city].filter(Boolean).join(' · ') || '—' }}</div>
            </div>
          </div>
          <div style="text-align:right;">
            <div class="match-score">{{ u.score }}</div>
            <div class="muted" style="font-size:11px;">匹配分</div>
          </div>
        </div>
        <div class="muted" style="font-size:13px;">{{ u.reason }}</div>
        <div class="row" v-if="u.skills?.length">
          <span v-for="s in u.skills.slice(0,4)" :key="s" class="tag">{{ s }}</span>
        </div>
        <div class="row" style="justify-content:flex-end;gap:8px;">
          <button
            v-if="u.relation === 'friend'"
            class="btn btn-sm btn-primary"
            @click="startDirect(u)"
            :disabled="dmLoading === u.id"
          >{{ dmLoading === u.id ? '打开中…' : '发消息' }}</button>
          <button
            v-else-if="u.relation === 'none' || u.relation === 'rejected'"
            class="btn btn-sm btn-primary"
            @click="applyFriend(u)"
            :disabled="applyLoading === u.id"
          >{{ applyLoading === u.id ? '申请中…' : '加好友' }}</button>
          <span v-else-if="u.relation === 'pending_sent'" class="tag tag-warning">已申请</span>
          <span v-else-if="u.relation === 'pending_received'" class="tag tag-info">待你处理</span>
        </div>
      </div>
    </div>

    <div class="row" style="justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
      <h3 class="section-title" style="margin:0;">{{ roomSearch.trim() ? '讨论组搜索结果' : '推荐讨论组' }}</h3>
      <input
        v-model="roomSearch"
        class="form-input"
        style="max-width:260px;"
        placeholder="搜索讨论组：名称 / 标签…"
      />
    </div>

    <!-- 搜索模式：从全部讨论组中过滤 -->
    <div v-if="roomSearch.trim()">
      <div v-if="!searchedRooms.length" class="state-panel">
        <div class="state-icon">搜</div>
        <div class="state-title">没有匹配的讨论组</div>
        <div class="state-copy">换个关键词试试，或去讨论区手动浏览、创建新的讨论群。</div>
        <div class="hero-actions" style="justify-content:center;">
          <router-link to="/chat" class="btn btn-primary btn-sm">去讨论区</router-link>
        </div>
      </div>
      <div v-else class="agent-grid">
        <div v-for="r in searchedRooms" :key="r.id" class="match-card">
          <div class="row" style="justify-content:space-between;align-items:flex-start;">
            <div>
              <div style="font-weight:600;font-size:16px;font-family:var(--font-serif);">{{ r.name }}</div>
              <div class="muted" style="font-size:12px;margin-top:4px;">{{ r.member_count }} 人</div>
            </div>
            <span v-if="r.is_member" class="tag tag-success">已加入</span>
          </div>
          <div v-if="r.description" class="muted" style="font-size:13px;">{{ r.description }}</div>
          <div class="row" v-if="r.tags?.length">
            <span v-for="t in r.tags" :key="t" class="tag">{{ t }}</span>
          </div>
          <div class="row" style="justify-content:flex-end;">
            <button v-if="r.is_member" class="btn btn-sm" @click="router.push('/chat')">进入群聊</button>
            <button v-else class="btn btn-sm btn-primary" @click="joinAndGo(r)">加入群聊</button>
          </div>
        </div>
      </div>
    </div>

    <!-- 默认：推荐讨论组 -->
    <template v-else>
    <div v-if="loading" class="loading-stack"><div class="skeleton-card"></div><div class="skeleton-card"></div></div>
    <div v-else-if="!rooms.length" class="state-panel">
      <div class="state-icon">群</div>
      <div class="state-title">暂无推荐讨论组</div>
      <div class="state-copy">画像维度越完整，推荐越容易命中。你也可以直接进入讨论交流查看现有群组。</div>
      <div class="hero-actions" style="justify-content:center;">
        <router-link to="/profile" class="btn btn-sm">补充画像</router-link>
        <router-link to="/chat" class="btn btn-primary btn-sm">查看群聊</router-link>
      </div>
    </div>
    <div v-else class="agent-grid">
      <div v-for="r in rooms" :key="r.id" class="match-card">
        <div class="row" style="justify-content:space-between;align-items:flex-start;">
          <div>
            <div style="font-weight:600;font-size:16px;font-family:var(--font-serif);">{{ r.name }}</div>
            <div class="muted" style="font-size:12px;margin-top:4px;">{{ r.member_count }} 人</div>
          </div>
          <div style="text-align:right;">
            <div class="match-score">{{ r.match_score }}</div>
            <div class="muted" style="font-size:11px;">匹配分</div>
          </div>
        </div>
        <div class="muted" style="font-size:13px;">{{ r.match_reason }}</div>
        <div class="row" v-if="r.tags?.length">
          <span v-for="t in r.tags" :key="t" class="tag">{{ t }}</span>
        </div>
        <div class="row" style="justify-content:flex-end;">
          <button class="btn btn-sm btn-primary" @click="joinAndGo(r)">加入群聊</button>
        </div>
      </div>
    </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import api from '../../api'
import { useAuthStore } from '../../stores/auth'
import UserAvatar from '../../components/UserAvatar.vue'
import { streamSse } from '../../utils/stream'
import { renderAiMarkdown } from '../../utils/markdown'

const router = useRouter()
const authStore = useAuthStore()
const rooms = ref<any[]>([])
const loading = ref(false)
const roomSearch = ref('')
const allRooms = ref<any[]>([])
const users = ref<any[]>([])
const loadingUsers = ref(false)
const dmLoading = ref<number | null>(null)
const applyLoading = ref<number | null>(null)
const jobs = ref<any[]>([])
const loadingJobs = ref(false)
const trackLoading = ref<number | null>(null)
const gap = ref<any>(null)

const topGap = computed(() => (gap.value?.gap || []).slice(0, 8))
const haveSkills = computed(() => (gap.value?.have || []).slice(0, 8))
const pathText = ref('')
const pathLoading = ref(false)
const pathHtml = computed(() => renderAiMarkdown(pathText.value))
const gapRingStyle = computed(() => {
  const c = gap.value?.coverage || 0
  const color = c >= 60 ? 'var(--success)' : c >= 30 ? 'var(--accent-gold, #B8975A)' : 'var(--danger)'
  return { background: `conic-gradient(${color} ${c * 3.6}deg, var(--border-light, #eee) 0deg)` }
})

const profileText = computed(() => {
  const u: any = authStore.user || {}
  return [u.major, u.target_city, u.target_position].filter(Boolean).join(' · ')
})

async function fetchRecommended() {
  loading.value = true
  try { const res: any = await api.get('/api/v1/chat/recommended'); rooms.value = res.data || [] }
  catch { rooms.value = [] } finally { loading.value = false }
}

async function fetchAllRooms() {
  try { const res: any = await api.get('/api/v1/chat/rooms'); allRooms.value = res.data || [] }
  catch { allRooms.value = [] }
}

const searchedRooms = computed(() => {
  const q = roomSearch.value.trim().toLowerCase()
  if (!q) return []
  return allRooms.value.filter((r: any) => {
    const name = String(r.name || '').toLowerCase()
    const desc = String(r.description || '').toLowerCase()
    const tags = Array.isArray(r.tags) ? r.tags.join(' ').toLowerCase() : ''
    return name.includes(q) || desc.includes(q) || tags.includes(q)
  })
})

async function fetchUsers() {
  loadingUsers.value = true
  try { const res: any = await api.get('/api/v1/portal/recommended-users'); users.value = res.data || [] }
  catch { users.value = [] } finally { loadingUsers.value = false }
}

async function fetchJobs() {
  loadingJobs.value = true
  try {
    const res: any = await api.get('/api/v1/portal/recommended-jobs', { params: { limit: 8 } })
    jobs.value = res.data?.items || []
  } catch { jobs.value = [] } finally { loadingJobs.value = false }
}

async function fetchGap() {
  try {
    const res: any = await api.get('/api/v1/portal/skill-gap')
    gap.value = res.code === 200 ? res.data : null
  } catch { gap.value = null }
}

async function genLearningPath() {
  if (pathLoading.value) return
  pathLoading.value = true
  pathText.value = ''
  try {
    await streamSse('/api/v1/career/learning-path/stream', { focus: '' }, {
      onDelta: (t) => { pathText.value += t },
      onError: () => { if (!pathText.value) pathText.value = '生成失败，请稍后重试。' },
    })
  } catch {
    if (!pathText.value) pathText.value = '生成失败，请稍后重试。'
  } finally {
    pathLoading.value = false
  }
}

function salaryText(j: any): string {
  const min = j.salary_min ? Math.round(j.salary_min) : ''
  const max = j.salary_max ? Math.round(j.salary_max) : ''
  if (!min && !max) return ''
  return `${min}${min && max ? '-' : ''}${max}K`
}

function scoreClass(s: number): string {
  if (s >= 75) return 'score-high'
  if (s >= 50) return 'score-mid'
  return 'score-low'
}

function goJob(j: any) {
  router.push(`/jobs/${j.id}`)
}

async function trackJob(j: any) {
  if (trackLoading.value || j._tracked) return
  trackLoading.value = j.id
  try {
    const res: any = await api.post('/api/v1/applications', { job_id: j.id, status: 'saved' })
    if (res.code === 200) j._tracked = true
  } catch { /* ignore */ } finally { trackLoading.value = null }
}

async function joinAndGo(r: any) {
  try { await api.post(`/api/v1/chat/rooms/${r.id}/join`) } catch {}
  router.push('/chat')
}

async function startDirect(u: any) {
  dmLoading.value = u.id
  try {
    const res: any = await api.post(`/api/v1/portal/direct/${u.id}`)
    if (res.code !== 200) throw new Error(res.message)
    router.push({ path: '/chat', query: { dm: String(res.data.id) } })
  } catch {
    // ignore
  } finally {
    dmLoading.value = null
  }
}

async function applyFriend(u: any) {
  applyLoading.value = u.id
  try {
    const res: any = await api.post('/api/v1/friends/request', { user_id: u.id })
    if (res.code === 200) u.relation = 'pending_sent'
  } catch { /* ignore */ } finally {
    applyLoading.value = null
  }
}

onMounted(() => { fetchGap(); fetchJobs(); fetchUsers(); fetchRecommended(); fetchAllRooms() })
</script>

<style scoped>
.skill-label { font-size: 12px; font-weight: 600; margin: 6px 0 2px; }
.match-score.score-high { color: var(--success); }
.match-score.score-mid { color: var(--accent-gold, #B8975A); }
.match-score.score-low { color: var(--text-tertiary); }
.gap-card { margin-bottom: 24px; }
.gap-body { display: flex; gap: 28px; align-items: flex-start; flex-wrap: wrap; }
.gap-ring-wrap { flex: 0 0 auto; }
.gap-ring { position: relative; width: 104px; height: 104px; border-radius: 50%; display: flex; flex-direction: column; align-items: center; justify-content: center; }
.gap-ring::before { content: ''; position: absolute; width: 80px; height: 80px; border-radius: 50%; background: var(--bg-card, #fff); }
.gap-num { font-size: 26px; font-weight: 700; z-index: 1; }
.gap-cap { font-size: 11px; color: var(--text-tertiary); z-index: 1; }
.gap-block { margin-bottom: 10px; }
.gap-tag { margin: 3px; display: inline-flex; align-items: center; gap: 4px; }
.gap-count { font-style: normal; font-size: 11px; opacity: 0.7; }
.path-area { margin-top: 16px; padding-top: 14px; border-top: 1px dashed var(--border-color, #e0dfdb); }
.path-scroll {
  max-height: 320px;
  overflow-y: auto;
  padding-right: 8px;
  overscroll-behavior: contain;
}
.path-scroll::-webkit-scrollbar { width: 6px; }
.path-scroll::-webkit-scrollbar-track { background: var(--bg-secondary); }
.path-scroll::-webkit-scrollbar-thumb { background: rgba(184, 77, 50, 0.42); border-radius: 999px; }
.path-scroll::-webkit-scrollbar-thumb:hover { background: rgba(184, 77, 50, 0.62); }
@media (max-width: 720px) {
  .path-scroll { max-height: 260px; }
}
</style>
