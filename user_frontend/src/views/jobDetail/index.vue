<template>
  <div>
    <button class="btn btn-sm" @click="$router.back()" style="margin-bottom:16px;">← 返回</button>

    <div v-if="loading" class="empty-state">加载中…</div>
    <div v-else-if="!job" class="empty-state">岗位不存在或已下架</div>

    <div v-else class="card">
      <div class="row" style="justify-content:space-between;align-items:flex-start;">
        <div>
          <h2 style="margin:0;font-family:var(--font-serif);">{{ job.title }}</h2>
          <div class="muted" style="margin-top:6px;">{{ job.company }}</div>
        </div>
        <div class="row" style="align-items:center;gap:12px;">
          <button class="fav-btn" :class="{ on: favorited }" @click="toggleFav" :disabled="favLoading" :title="favorited ? '取消收藏' : '收藏岗位'">
            {{ favorited ? '★' : '☆' }}
          </button>
          <div v-if="salary" class="job-salary">{{ salary }}</div>
        </div>
      </div>

      <div class="row" style="margin:16px 0;">
        <span v-if="job.city" class="tag">{{ job.city }}</span>
        <span v-if="job.category" class="tag">{{ job.category }}</span>
        <span v-if="job.education" class="tag">{{ job.education }}</span>
        <span v-if="job.experience" class="tag">{{ job.experience }}</span>
        <span v-if="job.source" class="tag">来源：{{ job.source }}</span>
      </div>

      <h3 class="section-title">岗位描述</h3>
      <p style="white-space:pre-wrap;line-height:1.8;">{{ jobDescription }}</p>

      <div class="row" style="margin-top:24px;gap:12px;flex-wrap:wrap;">
        <button class="btn btn-primary" @click="goOptimize">用此岗位优化我的简历</button>
        <button class="btn" @click="goInterview">用此岗位模拟面试</button>
        <button v-if="!tracked" class="btn btn-primary" @click="addTrack" :disabled="tracking">{{ tracking ? '添加中…' : '加入投递追踪' }}</button>
        <router-link v-else to="/applications" class="btn btn-sm tag-success" style="text-decoration:none;">已在投递列表 · 查看进度</router-link>
        <a v-if="job.source_url" :href="job.source_url" target="_blank" class="btn btn-sm">查看原始来源 ↗</a>
      </div>
      <p class="muted" style="font-size:12px;margin-top:8px;">{{ job.publish_date || '' }}<span v-if="trackMsg" style="margin-left:8px;color:var(--success);">{{ trackMsg }}</span></p>
    </div>

    <!-- 画像速配（即时，无需简历） -->
    <div v-if="job" class="card">
      <div class="card-header">
        <span class="card-title">画像速配</span>
        <span class="tag tag-info">基于你的画像 · 命中/缺口技能</span>
      </div>
      <div v-if="pmLoading" class="empty-state">匹配中…</div>
      <div v-else-if="!pm" class="empty-state">
        暂无匹配结果，<a href="javascript:void(0)" @click="fetchProfileMatch">重试</a> 或先 <router-link to="/profile">完善画像</router-link>。
      </div>
      <template v-else>
        <div class="match-result">
          <div class="match-ring" :style="pmRingStyle">
            <div class="match-num">{{ pm.match_score }}</div>
            <div class="match-cap">适配度</div>
          </div>
          <div style="flex:1;min-width:0;">
            <div v-for="d in pm.dimensions" :key="d.name" class="dim-row">
              <div class="dim-head"><span>{{ d.name }}</span><span class="muted">{{ d.score }}/{{ d.full }}</span></div>
              <div class="progress-bar"><div class="progress-fill" :style="{ width: (d.score / d.full * 100) + '%' }"></div></div>
            </div>
          </div>
        </div>
        <div class="kw-area">
          <div v-if="pm.matched_skills?.length">
            <div class="sources-title" style="color:var(--success);">你已具备</div>
            <span v-for="k in pm.matched_skills" :key="'pm'+k" class="tag tag-success" style="margin:3px;">{{ k }}</span>
          </div>
          <div v-if="pm.missing_skills?.length" style="margin-top:10px;">
            <div class="sources-title" style="color:var(--danger);">投递前建议补齐</div>
            <span v-for="k in pm.missing_skills" :key="'px'+k" class="tag tag-danger" style="margin:3px;">{{ k }}</span>
          </div>
        </div>
      </template>
    </div>

    <!-- 简历适配度 -->
    <div v-if="job" class="card">
      <div class="card-header">
        <span class="card-title">简历适配度</span>
        <span class="tag tag-info">即时评分 · 关键词/方向/城市</span>
      </div>
      <div v-if="!resumes.length" class="empty-state">
        你还没有简历，<a href="javascript:void(0)" @click="goOptimize">先去创建一份</a>。
      </div>
      <template v-else>
        <div class="row" style="flex-wrap:nowrap;align-items:flex-end;gap:12px;">
          <div style="flex:1;">
            <label class="form-label">选择简历</label>
            <select v-model="selectedResume" class="form-input">
              <option v-for="r in resumes" :key="r.id" :value="r.id">{{ r.title }}</option>
            </select>
          </div>
          <button class="btn btn-primary" @click="runMatch" :disabled="matching">{{ matching ? '评分中…' : '计算适配度' }}</button>
        </div>

        <div v-if="match" class="match-result">
          <div class="match-ring" :style="ringStyle">
            <div class="match-num">{{ match.score }}</div>
            <div class="match-cap">适配度</div>
          </div>
          <div style="flex:1;min-width:0;">
            <div v-for="d in match.dimensions" :key="d.name" class="dim-row">
              <div class="dim-head"><span>{{ d.name }}</span><span class="muted">{{ d.score }}/{{ d.full }}</span></div>
              <div class="progress-bar"><div class="progress-fill" :style="{ width: (d.score / d.full * 100) + '%' }"></div></div>
              <div class="muted" style="font-size:12px;margin-top:2px;">{{ d.comment }}</div>
            </div>
          </div>
        </div>
        <div v-if="match" class="kw-area">
          <div v-if="match.matched.length">
            <div class="sources-title" style="color:var(--success);">已命中关键词</div>
            <span v-for="k in match.matched" :key="k" class="tag tag-success" style="margin:3px;">{{ k }}</span>
          </div>
          <div v-if="match.missing.length" style="margin-top:10px;">
            <div class="sources-title" style="color:var(--danger);">建议补充关键词</div>
            <span v-for="k in match.missing" :key="k" class="tag tag-danger" style="margin:3px;">{{ k }}</span>
          </div>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../../api'

const route = useRoute()
const router = useRouter()
const job = ref<any>(null)
const loading = ref(false)

const resumes = ref<any[]>([])
const selectedResume = ref<number | null>(null)
const match = ref<any>(null)
const matching = ref(false)
const tracked = ref(false)
const tracking = ref(false)
const trackMsg = ref('')
const favorited = ref(false)
const favLoading = ref(false)
const pm = ref<any>(null)
const pmLoading = ref(false)

const pmRingStyle = computed(() => {
  const s = pm.value?.match_score || 0
  const color = s >= 75 ? 'var(--success)' : s >= 50 ? 'var(--accent-gold, #B8975A)' : 'var(--danger)'
  return { background: `conic-gradient(${color} ${s * 3.6}deg, var(--border-light, #eee) 0deg)` }
})

const ringStyle = computed(() => {
  const s = match.value?.score || 0
  const color = s >= 75 ? 'var(--success)' : s >= 50 ? 'var(--accent-gold, #B8975A)' : 'var(--danger)'
  return { background: `conic-gradient(${color} ${s * 3.6}deg, var(--border-light, #eee) 0deg)` }
})

const salary = computed(() => {
  if (!job.value) return ''
  const { salary_min, salary_max } = job.value
  if (!salary_min && !salary_max) return ''
  const a = salary_min ? Math.round(salary_min) : ''
  const b = salary_max ? Math.round(salary_max) : ''
  return `${a}${a && b ? '-' : ''}${b}K`
})

const jobDescription = computed(() => {
  const raw = (job.value?.description ?? '').toString().trim()
  // 纯空白、或采集残留的空 JSON（如 {} / [] / null）都按「暂无描述」处理
  if (!raw || raw === '{}' || raw === '[]' || raw.toLowerCase() === 'null') {
    return '该岗位暂无详细描述。'
  }
  return raw
})

async function fetchJob() {
  loading.value = true
  try {
    const res: any = await api.get(`/api/v1/portal/jobs/${route.params.id}`)
    job.value = res.code === 200 ? res.data : null
  } catch { job.value = null } finally { loading.value = false }
}

async function fetchProfileMatch() {
  pmLoading.value = true
  try {
    const res: any = await api.get(`/api/v1/portal/jobs/${route.params.id}/profile-match`)
    pm.value = res.code === 200 ? res.data : null
  } catch { pm.value = null } finally { pmLoading.value = false }
}

function goOptimize() {
  // 带上目标岗位 id，简历页可据此预选
  router.push({ path: '/resume', query: { job: String(route.params.id) } })
}

function goInterview() {
  router.push({
    path: '/interview',
    query: {
      job: String(route.params.id),
      position: job.value?.title || '',
    },
  })
}

async function fetchResumes() {
  try {
    const res: any = await api.get('/api/v1/resume')
    resumes.value = res.data || []
    if (resumes.value.length) selectedResume.value = resumes.value[0].id
  } catch { resumes.value = [] }
}

async function runMatch() {
  if (!selectedResume.value || matching.value) return
  matching.value = true
  try {
    const res: any = await api.post('/api/v1/resume/match', {
      resume_id: selectedResume.value,
      job_id: Number(route.params.id),
    })
    match.value = res.code === 200 ? res.data : null
  } catch { match.value = null } finally { matching.value = false }
}

async function checkTracked() {
  try {
    const res: any = await api.get('/api/v1/applications')
    const list = res.data || []
    tracked.value = list.some((a: any) => a.job_id === Number(route.params.id))
  } catch { tracked.value = false }
}

async function checkFavorited() {
  try {
    const res: any = await api.get('/api/v1/favorites/ids', { params: { target_type: 'job' } })
    const ids: number[] = res.data || []
    favorited.value = ids.includes(Number(route.params.id))
  } catch { favorited.value = false }
}

async function toggleFav() {
  if (favLoading.value) return
  favLoading.value = true
  try {
    const res: any = await api.post('/api/v1/favorites/toggle', {
      target_type: 'job',
      target_id: Number(route.params.id),
    })
    if (res.code !== 200) throw new Error(res.message)
    favorited.value = !!res.data?.favorited
  } catch { /* ignore */ } finally { favLoading.value = false }
}

async function addTrack() {
  if (tracking.value) return
  tracking.value = true
  trackMsg.value = ''
  try {
    const res: any = await api.post('/api/v1/applications', {
      job_id: Number(route.params.id),
      resume_id: selectedResume.value || null,
      status: 'saved',
    })
    if (res.code !== 200) throw new Error(res.message)
    tracked.value = true
    trackMsg.value = '已加入投递列表'
  } catch (e: any) {
    trackMsg.value = e?.message || '添加失败'
  } finally {
    tracking.value = false
  }
}

onMounted(() => { fetchJob(); fetchProfileMatch(); fetchResumes(); checkTracked(); checkFavorited() })
</script>

<style scoped>
.job-salary { color: var(--accent-vermilion); font-size: 22px; font-weight: 600; white-space: nowrap; }
.fav-btn {
  background: none; border: 1px solid var(--border-light); border-radius: 8px;
  width: 36px; height: 36px; font-size: 20px; line-height: 1; cursor: pointer; color: var(--text-tertiary);
}
.fav-btn.on { color: var(--accent-vermilion); border-color: var(--accent-vermilion); }
.fav-btn:disabled { opacity: 0.5; cursor: default; }
.match-result { display: flex; flex-wrap: wrap; gap: 24px; align-items: center; margin-top: 18px; }
.match-ring { position: relative; flex: 0 0 92px; width: 92px; height: 92px; border-radius: 50%; display: flex; flex-direction: column; align-items: center; justify-content: center; }
.match-ring::before { content: ''; position: absolute; width: 70px; height: 70px; border-radius: 50%; background: var(--bg-card, #fff); }
.match-num { font-size: 26px; font-weight: 700; z-index: 1; }
.match-cap { font-size: 11px; color: var(--text-tertiary); z-index: 1; }
.dim-row { margin-bottom: 12px; }
.dim-head { display: flex; justify-content: space-between; font-size: 13px; color: var(--text-primary); }
.progress-bar { height: 6px; background: var(--border-light, #eee); border-radius: 4px; margin-top: 4px; overflow: hidden; }
.progress-fill { height: 100%; background: var(--accent-vermilion, #C23B22); border-radius: 4px; transition: width .3s; }
.kw-area { margin-top: 16px; padding-top: 14px; border-top: 1px dashed var(--border-color, #e0dfdb); }
.sources-title { font-size: 13px; font-weight: 600; margin-bottom: 6px; }
</style>
