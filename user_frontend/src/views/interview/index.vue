<template>
  <div>
    <!-- 开场设置 -->
    <div v-if="phase === 'setup'">
      <section class="experience-hero">
        <div>
          <div class="hero-kicker">INTERVIEW ARENA</div>
          <h2 class="hero-title">先练出能打的面试表达</h2>
          <p class="hero-copy">
            三位面试官会围绕求职动机、专业能力、业务理解依次追问。不要只背答案，重点训练结构、证据和临场追问能力。
          </p>
          <div class="prompt-strip">
            <button v-for="p in presets" :key="p" class="prompt-chip" @click="position = p">{{ p }}</button>
          </div>
        </div>
        <div class="hero-panel">
          <div class="hero-panel-title">训练建议</div>
          <div class="check-list">
            <div class="check-row done"><span class="check-dot">✓</span><span>回答尽量用 STAR 或“结论-证据-反思”</span></div>
            <div class="check-row done"><span class="check-dot">✓</span><span>项目经历要给出数据、技术难点和你的贡献</span></div>
            <div class="check-row done"><span class="check-dot">✓</span><span>结束后按报告补简历与面试素材</span></div>
          </div>
        </div>
      </section>

      <div class="card">
        <div class="card-header">
          <span class="card-title">AI 模拟面试</span>
          <span class="tag tag-info">多面试官协作 · HR / 专业 / 业务总监</span>
        </div>
        <p class="muted" style="margin-bottom:14px;font-size:13px;">
          三位面试官将围绕求职动机、专业能力、业务理解等维度依次提问，共 {{ totalGuess }} 道题。结束后给出多维度评分与改进建议。
        </p>
        <div class="row" style="flex-wrap:nowrap;align-items:flex-end;gap:12px;">
          <div style="flex:1;">
            <label class="form-label">目标岗位</label>
            <input v-model="position" class="form-input" placeholder="例如：前端开发工程师 / 数据分析师" @keyup.enter="start" />
          </div>
          <button class="btn btn-primary" @click="start" :disabled="loading">{{ loading ? '准备中…' : '开始面试' }}</button>
        </div>
        <div class="row" style="margin-top:14px;gap:8px;flex-wrap:wrap;">
          <span class="toolbar-hint">快速选择：</span>
          <button v-for="p in presets" :key="p" class="prompt-chip" @click="position = p">{{ p }}</button>
        </div>

        <div v-if="history.length" style="margin-top:22px;">
          <div class="sources-title">历史面试</div>
          <table class="data-table">
            <thead><tr><th>岗位</th><th>状态</th><th>总分</th><th>时间</th><th></th></tr></thead>
            <tbody>
              <tr v-for="h in history" :key="h.id">
                <td>{{ h.target_position }}</td>
                <td><span class="tag" :class="h.status === 'finished' ? 'tag-success' : 'tag-warning'">{{ h.status === 'finished' ? '已完成' : '进行中' }}</span></td>
                <td>{{ h.overall_score ?? '—' }}</td>
                <td class="muted">{{ formatTime(h.created_at) }}</td>
                <td><a href="javascript:void(0)" @click="openHistory(h.id)">查看</a></td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="state-panel compact" style="margin-top:22px;">
          <div class="state-icon">面</div>
          <div class="state-title">还没有历史面试</div>
          <div class="state-copy">开始第一场后，这里会沉淀你的面试记录和评分报告。</div>
        </div>
      </div>
    </div>

    <!-- 面试进行中 -->
    <div v-if="phase === 'interview'">
      <div class="card" style="position:sticky;top:0;z-index:2;">
        <div class="row" style="justify-content:space-between;align-items:center;">
          <div>
            <span class="card-title">{{ position }}</span>
            <span class="tag tag-info" style="margin-left:8px;">{{ progress.interviewer }}</span>
          </div>
          <div class="muted">第 {{ progress.current }} / {{ progress.total }} 题</div>
        </div>
        <div class="progress-bar"><div class="progress-fill" :style="{ width: barWidth }"></div></div>
        <div class="muted" style="font-size:12px;margin-top:6px;">考察维度：{{ progress.focus }}</div>
      </div>

      <div class="card chat-stream">
        <div v-for="(t, i) in transcript" :key="i" class="bubble-row" :class="t.role">
          <div class="bubble">
            <div v-if="t.role === 'interviewer'" class="bubble-name">{{ t.interviewer }}</div>
            <div class="bubble-text">{{ t.content }}</div>
          </div>
        </div>
        <div v-if="thinking" class="bubble-row interviewer">
          <div class="bubble"><div class="bubble-text muted">面试官思考中…</div></div>
        </div>
      </div>

      <div class="card">
        <textarea v-model="answer" class="form-input" rows="4" placeholder="输入你的回答…（Ctrl/⌘ + Enter 提交）" @keydown.enter.exact.prevent @keydown.meta.enter="submit" @keydown.ctrl.enter="submit"></textarea>
        <div class="row" style="justify-content:flex-end;margin-top:10px;">
          <button class="btn btn-primary" @click="submit" :disabled="thinking || !answer.trim()">{{ thinking ? '提交中…' : '提交回答' }}</button>
        </div>
      </div>
    </div>

    <!-- 终评报告 -->
    <div v-if="phase === 'report'">
      <div class="card report-head">
        <div>
          <div class="card-title">面试评估报告 · {{ position }}</div>
          <p class="muted" style="margin-top:6px;font-size:13px;">{{ report.summary }}</p>
        </div>
        <div class="score-ring" :style="ringStyle">
          <div class="score-num">{{ report.overall_score ?? '—' }}</div>
          <div class="score-cap">综合分</div>
        </div>
      </div>

      <div class="card" v-if="report.dimensions?.length">
        <div class="card-header"><span class="card-title">能力维度</span></div>
        <div v-for="d in report.dimensions" :key="d.name" class="dim-row">
          <div class="dim-head"><span>{{ d.name }}</span><span class="dim-score">{{ d.score ?? '—' }}</span></div>
          <div class="progress-bar"><div class="progress-fill" :style="{ width: (d.score || 0) + '%' }"></div></div>
          <div class="muted" style="font-size:12px;margin-top:4px;">{{ d.comment }}</div>
        </div>
      </div>

      <div class="card" v-if="report.per_interviewer?.length">
        <div class="card-header"><span class="card-title">各面试官评价</span></div>
        <div v-for="p in report.per_interviewer" :key="p.interviewer" class="iv-row">
          <div class="iv-head"><span class="tag tag-info">{{ p.interviewer }}</span><span class="dim-score">{{ p.score ?? '—' }}</span></div>
          <div class="muted" style="font-size:13px;margin-top:4px;">{{ p.comment }}</div>
        </div>
      </div>

      <div class="card grid-2">
        <div v-if="report.strengths?.length">
          <div class="sources-title" style="color:var(--success);">表现亮点</div>
          <ul class="tip-list"><li v-for="(s, i) in report.strengths" :key="i">{{ s }}</li></ul>
        </div>
        <div v-if="report.improvements?.length">
          <div class="sources-title" style="color:var(--danger);">改进建议</div>
          <ul class="tip-list"><li v-for="(s, i) in report.improvements" :key="i">{{ s }}</li></ul>
        </div>
      </div>

      <div class="card">
        <details>
          <summary style="cursor:pointer;color:var(--text-secondary);">查看完整面试记录</summary>
          <div class="chat-stream" style="margin-top:12px;">
            <div v-for="(t, i) in transcript" :key="i" class="bubble-row" :class="t.role">
              <div class="bubble">
                <div v-if="t.role === 'interviewer'" class="bubble-name">{{ t.interviewer }}</div>
                <div class="bubble-text">{{ t.content }}</div>
              </div>
            </div>
          </div>
        </details>
      </div>

      <div class="row" style="justify-content:center;margin-top:8px;">
        <button class="btn btn-primary" @click="reset">再来一场</button>
      </div>
    </div>

    <div v-if="error" class="card"><div class="empty-state" style="color:var(--danger);">{{ error }}</div></div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import api from '../../api'

const route = useRoute()
const presets = ['前端开发工程师', '后端开发工程师', '数据分析师', '产品经理', '人力资源专员']
const totalGuess = 6

const phase = ref<'setup' | 'interview' | 'report'>('setup')
const position = ref('')
const sessionId = ref<number | null>(null)
const transcript = ref<any[]>([])
const answer = ref('')
const progress = ref<any>({ current: 1, total: totalGuess, interviewer: '', focus: '' })
const report = ref<any>({})
const loading = ref(false)
const thinking = ref(false)
const error = ref('')
const history = ref<any[]>([])

const barWidth = computed(() => `${Math.round(((progress.value.current - 1) / progress.value.total) * 100)}%`)
const ringStyle = computed(() => {
  const s = report.value.overall_score || 0
  const color = s >= 80 ? 'var(--success)' : s >= 60 ? 'var(--accent-gold)' : 'var(--danger)'
  return { background: `conic-gradient(${color} ${s * 3.6}deg, var(--border-light, #eee) 0deg)` }
})

async function start() {
  if (loading.value) return
  if (!position.value.trim()) {
    error.value = '请先填写目标岗位。'
    return
  }
  loading.value = true
  error.value = ''
  try {
    const jobId = route.query.job ? Number(route.query.job) : null
    const res: any = await api.post('/api/v1/interview/start', { target_position: position.value.trim(), job_id: jobId })
    if (res.code !== 200) throw new Error(res.message || '发起失败')
    sessionId.value = res.data.session_id
    progress.value = res.data.progress
    transcript.value = [{ role: 'interviewer', interviewer: res.data.progress.interviewer, content: res.data.question }]
    phase.value = 'interview'
  } catch (e: any) {
    error.value = e?.message || '发起面试失败'
  } finally {
    loading.value = false
  }
}

async function submit() {
  if (thinking.value || !answer.value.trim() || !sessionId.value) return
  thinking.value = true
  error.value = ''
  transcript.value.push({ role: 'candidate', content: answer.value.trim() })
  const myAnswer = answer.value.trim()
  answer.value = ''
  try {
    const res: any = await api.post(`/api/v1/interview/${sessionId.value}/answer`, { answer: myAnswer })
    if (res.code !== 200) throw new Error(res.message || '提交失败')
    if (res.data.done) {
      report.value = res.data.report
      phase.value = 'report'
    } else {
      progress.value = res.data.progress
      transcript.value.push({ role: 'interviewer', interviewer: res.data.progress.interviewer, content: res.data.question })
    }
  } catch (e: any) {
    error.value = e?.message || '提交回答失败'
  } finally {
    thinking.value = false
  }
}

async function openHistory(id: number) {
  try {
    const res: any = await api.get(`/api/v1/interview/${id}`)
    if (res.code !== 200) return
    const s = res.data
    position.value = s.target_position
    sessionId.value = s.id
    transcript.value = s.transcript || []
    if (s.status === 'finished' && s.report) {
      report.value = s.report
      phase.value = 'report'
    } else {
      progress.value = { current: (s.turn_index || 0) + 1, total: s.total_turns, interviewer: '', focus: '' }
      phase.value = 'interview'
    }
  } catch { /* ignore */ }
}

function reset() {
  phase.value = 'setup'
  position.value = ''
  sessionId.value = null
  transcript.value = []
  report.value = {}
  fetchHistory()
}

async function fetchHistory() {
  try {
    const res: any = await api.get('/api/v1/interview/sessions')
    history.value = res.data || []
  } catch { history.value = [] }
}

function formatTime(t: string) {
  if (!t) return ''
  const d = new Date(t)
  return Number.isNaN(d.getTime()) ? t : d.toLocaleString('zh-CN', { hour12: false })
}

onMounted(() => {
  if (route.query.position) position.value = String(route.query.position)
  fetchHistory()
})
</script>

<style scoped>
.progress-bar { height: 6px; background: var(--border-light, #eee); border-radius: 4px; margin-top: 10px; overflow: hidden; }
.progress-fill { height: 100%; background: linear-gradient(90deg, var(--accent-sage), var(--accent-vermilion)); border-radius: 4px; transition: width .3s; }
.chat-stream { display: flex; flex-direction: column; gap: 14px; }
.bubble-row { display: flex; }
.bubble-row.candidate { justify-content: flex-end; }
.bubble { max-width: 78%; padding: 12px 14px; border-radius: 12px; line-height: 1.6; }
.bubble-row.interviewer .bubble { background: var(--bg-tertiary, #f4f5f7); border-top-left-radius: 2px; }
.bubble-row.candidate .bubble { background: var(--accent-vermilion); color: var(--bg-primary); border-top-right-radius: 2px; }
.bubble-name { font-size: 12px; font-weight: 600; color: var(--text-secondary); margin-bottom: 4px; }
.bubble-text { white-space: pre-wrap; }
.report-head { display: flex; justify-content: space-between; align-items: center; gap: 20px; }
.score-ring { position: relative; flex: 0 0 96px; width: 96px; height: 96px; border-radius: 50%; display: flex; flex-direction: column; align-items: center; justify-content: center; }
.score-ring::before { content: ''; position: absolute; width: 72px; height: 72px; border-radius: 50%; background: var(--bg-primary); }
.score-num { font-size: 26px; font-weight: 700; z-index: 1; }
.score-cap { font-size: 11px; color: var(--text-tertiary); z-index: 1; }
.dim-row { margin-bottom: 16px; }
.dim-head { display: flex; justify-content: space-between; font-size: 14px; color: var(--text-primary); }
.dim-score { font-weight: 700; }
.iv-row { padding: 10px 0; border-bottom: 1px dashed var(--border-light, #eee); }
.iv-head { display: flex; justify-content: space-between; align-items: center; }
.sources-title { font-size: 13px; font-weight: 600; color: var(--text-secondary); margin-bottom: 10px; }
.grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
.tip-list { margin: 0; padding-left: 18px; line-height: 1.8; color: var(--text-primary); font-size: 14px; }
</style>
