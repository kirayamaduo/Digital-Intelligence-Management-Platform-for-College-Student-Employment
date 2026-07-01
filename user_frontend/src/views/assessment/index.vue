<template>
  <div>
    <!-- 问卷 -->
    <div v-if="step === 'quiz'" class="card">
      <div class="card-header">
        <span class="card-title">职业定位测评</span>
        <span class="tag tag-info">{{ questions.length || 15 }} 题 · 约 {{ estMinutes }} 分钟</span>
      </div>
      <p class="muted" style="margin-bottom:16px;font-size:13px;">
        基于兴趣与价值观的轻量测评，完成后由「职业规划师」结合你的画像与平台岗位数据生成解读报告。
      </p>

      <div v-if="history.length" class="last-report-bar">
        <span>你已有 {{ history.length }} 次测评记录</span>
        <button class="btn btn-sm" @click="viewLast">查看上次报告</button>
      </div>

      <div v-if="loadingQ" class="empty-state">加载题目…</div>
      <template v-else>
        <div class="progress-bar" style="margin-bottom:20px;">
          <div class="progress-fill" :style="{ width: progressPct + '%' }"></div>
        </div>
        <div class="q-block">
          <div class="q-num">第 {{ currentIdx + 1 }} / {{ questions.length }} 题</div>
          <div class="q-text">{{ currentQ?.text }}</div>
          <div class="opt-list">
            <label
              v-for="o in currentQ?.options || []"
              :key="o.id"
              class="opt-item"
              :class="{ selected: answers[currentQ.id] === o.id }"
            >
              <input type="radio" :name="currentQ.id" :value="o.id" v-model="answers[currentQ.id]" />
              <span>{{ o.label }}</span>
            </label>
          </div>
        </div>
        <div class="row" style="justify-content:space-between;margin-top:20px;">
          <button class="btn btn-sm" :disabled="currentIdx === 0" @click="prev">上一题</button>
          <button v-if="currentIdx < questions.length - 1" class="btn btn-primary btn-sm" :disabled="!answers[currentQ?.id]" @click="next">下一题</button>
          <button v-else class="btn btn-primary" :disabled="!allAnswered || submitting" @click="submit">
            {{ submitting ? '生成报告中…' : '提交并生成报告' }}
          </button>
        </div>
      </template>
    </div>

    <!-- 报告 -->
    <div v-else-if="step === 'report' && report" class="report-wrap">
      <div class="card">
        <div class="card-header">
          <span class="card-title">测评报告</span>
          <span class="tag" :class="aiLoading ? 'tag-info' : 'tag-success'">{{ aiLoading ? '职业规划师解读中…' : '职业规划师解读' }}</span>
        </div>
        <p v-if="aiLoading && !reportParsed.summary" class="skeleton-line"></p>
        <p v-else class="report-summary">{{ reportParsed.summary }}</p>
      </div>

      <div class="grid-2" style="margin-top:20px;">
        <div class="card">
          <div class="card-header"><span class="card-title">维度画像</span></div>
          <div v-for="d in result?.dimensions || []" :key="d.key" class="dim-row">
            <div class="dim-head"><span>{{ d.name }}</span><span class="muted">{{ d.score }}</span></div>
            <div class="progress-bar"><div class="progress-fill" :style="{ width: dimPct(d) + '%' }"></div></div>
          </div>
        </div>
        <div class="card">
          <div class="card-header"><span class="card-title">系统推荐方向</span></div>
          <button v-for="(d, i) in result?.directions || []" :key="d.key" class="dir-item" @click="goJobs(d)">
            <span class="dir-rank">{{ i + 1 }}</span>
            <span>{{ d.name }}</span>
            <span class="muted" style="margin-left:auto;font-size:12px;">匹配 {{ d.score }} ›</span>
          </button>
        </div>
      </div>

      <template v-if="aiLoading && !reportParsed.strengths?.length">
        <div class="card" style="margin-top:20px;">
          <div class="card-header"><span class="card-title">AI 解读生成中</span></div>
          <p class="skeleton-line"></p>
          <p class="skeleton-line" style="width:80%;"></p>
          <p class="skeleton-line" style="width:60%;"></p>
        </div>
      </template>

      <div class="card" style="margin-top:20px;" v-if="reportParsed.strengths?.length">
        <div class="card-header"><span class="card-title">核心优势</span></div>
        <span v-for="s in reportParsed.strengths" :key="s" class="tag tag-success" style="margin:4px;">{{ s }}</span>
      </div>

      <div v-for="d in reportParsed.directions || []" :key="d.name" class="card" style="margin-top:16px;">
        <div class="card-header">
          <span class="card-title">{{ d.name }}</span>
          <span class="tag" :class="d.fit === '高' ? 'tag-success' : 'tag-info'">适配度 {{ d.fit || '中' }}</span>
        </div>
        <p style="margin:0 0 10px;font-size:14px;">{{ d.reason }}</p>
        <ul v-if="d.actions?.length" class="action-list">
          <li v-for="a in d.actions" :key="a">{{ a }}</li>
        </ul>
      </div>

      <div class="card" style="margin-top:16px;" v-if="reportParsed.next_steps?.length">
        <div class="card-header"><span class="card-title">行动建议</span></div>
        <ol class="action-list">
          <li v-for="(s, i) in reportParsed.next_steps" :key="i">{{ s }}</li>
        </ol>
      </div>

      <div class="card" style="margin-top:16px;" v-if="reportParsed.risks?.length">
        <div class="card-header"><span class="card-title">需要注意</span></div>
        <ul class="action-list">
          <li v-for="(r, i) in reportParsed.risks" :key="i">{{ r }}</li>
        </ul>
      </div>

      <div class="row" style="margin-top:20px;gap:12px;flex-wrap:wrap;">
        <button class="btn btn-primary" @click="goAgents" :disabled="aiLoading">与职业规划师深入交流</button>
        <button class="btn btn-sm" @click="goJobs(result?.directions?.[0])" :disabled="!result?.directions?.length">浏览匹配岗位</button>
        <button class="btn btn-sm" @click="retake">重新测评</button>
      </div>
    </div>

    <!-- 历史 -->
    <div v-if="history.length" class="card" style="margin-top:24px;">
      <div class="card-header"><span class="card-title">历史测评</span></div>
      <div v-for="h in history" :key="h.id" class="hist-item" @click="loadHistory(h)">
        <span>{{ formatTime(h.created_at) }}</span>
        <span class="muted">{{ (h.directions || []).map((x: any) => x.name).join(' · ') }}</span>
        <span class="btn btn-sm" style="margin-left:auto;">查看</span>
      </div>
    </div>

    <p v-if="err" style="color:var(--danger);font-size:13px;margin-top:10px;">{{ err }}</p>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import api from '../../api'
import { streamSse } from '../../utils/stream'

const router = useRouter()
const step = ref<'quiz' | 'report'>('quiz')
const questions = ref<any[]>([])
const loadingQ = ref(false)
const submitting = ref(false)
const aiLoading = ref(false)
const answers = reactive<Record<string, string>>({})
const currentIdx = ref(0)
const result = ref<any>(null)
const history = ref<any[]>([])
const err = ref('')

const currentQ = computed(() => questions.value[currentIdx.value])
const progressPct = computed(() => questions.value.length ? ((currentIdx.value + 1) / questions.value.length) * 100 : 0)
const allAnswered = computed(() => questions.value.every(q => answers[q.id]))
const estMinutes = computed(() => Math.max(3, Math.ceil((questions.value.length || 15) * 0.4)))

const reportParsed = computed(() => {
  const raw = result.value?.ai_report
  if (!raw) return {}
  try { return JSON.parse(raw) } catch { return { summary: raw } }
})

const report = computed(() => result.value)

function dimPct(d: any) {
  const full = d.full || d.score || 1
  return Math.min(100, Math.round((d.score / full) * 100))
}

function formatTime(t: string) {
  if (!t) return ''
  const d = new Date(t)
  return Number.isNaN(d.getTime()) ? t : d.toLocaleString('zh-CN', { hour12: false })
}

function next() {
  if (currentIdx.value < questions.value.length - 1) currentIdx.value++
}
function prev() {
  if (currentIdx.value > 0) currentIdx.value--
}

async function fetchQuestions() {
  loadingQ.value = true
  try {
    const res: any = await api.get('/api/v1/assessment/questions')
    questions.value = res.data || []
  } catch { questions.value = [] } finally { loadingQ.value = false }
}

async function fetchHistory() {
  try {
    const res: any = await api.get('/api/v1/assessment/history')
    history.value = res.data || []
  } catch { history.value = [] }
}

async function submit() {
  if (!allAnswered.value || submitting.value) return
  err.value = ''
  submitting.value = true
  aiLoading.value = true
  // 维度/方向本地秒出，AI 解读流式补全
  result.value = { dimensions: [], directions: [], ai_report: '' }
  let buffer = ''
  try {
    await streamSse('/api/v1/assessment/submit/stream', { answers: { ...answers } }, {
      onEvent: (event, data) => {
        if (event === 'scores') {
          result.value = { ...result.value, dimensions: data.dimensions || [], directions: data.directions || [] }
          step.value = 'report'
        } else if (event === 'delta') {
          buffer += data?.text || ''
        } else if (event === 'done') {
          result.value = data
          aiLoading.value = false
          fetchHistory()
        }
      },
      onError: (message) => { err.value = message || '生成失败' },
    })
    // 兜底：若没有收到 done 但有缓冲文本
    if (aiLoading.value && buffer) {
      try { result.value = { ...result.value, ai_report: buffer } } catch { /* ignore */ }
    }
  } catch (e: any) {
    err.value = e?.message || '提交失败'
  } finally {
    submitting.value = false
    aiLoading.value = false
  }
}

function loadHistory(h: any) {
  result.value = h
  aiLoading.value = false
  step.value = 'report'
}

function viewLast() {
  if (history.value.length) loadHistory(history.value[0])
}

function retake() {
  step.value = 'quiz'
  currentIdx.value = 0
  Object.keys(answers).forEach(k => delete answers[k])
  result.value = null
  aiLoading.value = false
}

function goJobs(d: any) {
  const kw = (d?.name || '').split(/[\/、]/)[0].trim()
  router.push({ path: '/home', query: kw ? { keyword: kw } : {} })
}

function goAgents() {
  const dirs = (result.value?.directions || []).map((x: any) => x.name).slice(0, 3).join('、')
  const strengths = (reportParsed.value?.strengths || []).slice(0, 3).join('、')
  const summary = reportParsed.value?.summary || ''
  const prefill = `我刚完成职业测评。系统推荐方向：${dirs || '暂无'}。${strengths ? '核心优势：' + strengths + '。' : ''}${summary ? '总评：' + summary + ' ' : ''}请结合我的画像，给我三条具体、可执行的求职路线和下一步动作。`
  router.push({ path: '/agents', query: { role: 'career', prefill } })
}

onMounted(() => { fetchQuestions(); fetchHistory() })
</script>

<style scoped>
.q-block { padding: 8px 0; }
.q-num { font-size: 12px; color: var(--text-tertiary); margin-bottom: 8px; }
.q-text { font-size: 17px; font-weight: 600; font-family: var(--font-serif); margin-bottom: 16px; line-height: 1.6; }
.opt-list { display: flex; flex-direction: column; gap: 10px; }
.opt-item {
  display: flex; align-items: flex-start; gap: 10px; padding: 12px 14px;
  border: 1px solid var(--border-light); border-radius: 8px; cursor: pointer; font-size: 14px; line-height: 1.5;
}
.opt-item.selected { border-color: var(--accent-vermilion); background: rgba(194,59,34,0.04); }
.opt-item input {
  margin-top: 3px;
  flex-shrink: 0;
  accent-color: var(--accent-vermilion);
}
.report-summary { font-size: 15px; line-height: 1.8; margin: 0; }
.dim-row { margin-bottom: 12px; }
.dim-head { display: flex; justify-content: space-between; font-size: 13px; margin-bottom: 4px; }
.dir-item {
  display: flex; align-items: center; gap: 10px; width: 100%; padding: 10px 4px;
  border: none; border-bottom: 1px solid var(--border-light); background: transparent;
  text-align: left; font-size: 14px; cursor: pointer; color: var(--text-primary); transition: color .15s ease;
}
.dir-item:hover { color: var(--accent-vermilion); }
.dir-item:last-child { border-bottom: none; }
.last-report-bar {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 10px 14px; margin-bottom: 16px; border: 1px dashed var(--border-light);
  border-radius: 8px; font-size: 13px; color: var(--text-secondary); background: var(--bg-secondary);
}
.skeleton-line {
  height: 14px; margin: 8px 0; border-radius: 6px;
  background: linear-gradient(90deg, var(--border-light) 25%, rgba(0,0,0,0.04) 37%, var(--border-light) 63%);
  background-size: 400% 100%; animation: shimmer 1.3s ease infinite;
}
@keyframes shimmer { 0% { background-position: 100% 0; } 100% { background-position: -100% 0; } }
.dir-rank {
  width: 22px; height: 22px; border-radius: 50%; background: var(--accent-vermilion); color: #fff;
  font-size: 12px; display: flex; align-items: center; justify-content: center; flex-shrink: 0;
}
.action-list { margin: 0; padding-left: 20px; font-size: 14px; line-height: 1.8; color: var(--text-secondary); }
.hist-item {
  display: flex; align-items: center; gap: 12px; padding: 12px 0; border-bottom: 1px solid var(--border-light);
  cursor: pointer; font-size: 13px;
}
.hist-item:hover { color: var(--accent-vermilion); }
.grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }
@media (max-width: 768px) { .grid-2 { grid-template-columns: 1fr; } }
</style>
