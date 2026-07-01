<template>
  <div>
    <!-- 开场设置 -->
    <div v-if="phase === 'setup'">
      <section class="experience-hero">
        <div>
          <div class="hero-kicker">INTERVIEW ARENA</div>
          <h2 class="hero-title">先练出能打的面试表达</h2>
          <p class="hero-copy">
            多位面试官会结合你的回答<b>自适应追问</b>，每答一题都有即时点评、乱答当场纠正；
            可选标准 / 压力 / 老板面，支持中英文、语音作答与<b>摄像头行为分析</b>。题数灵活（约 {{ MIN_Q }}–{{ MAX_Q }} 题）。
          </p>
          <div class="prompt-strip">
            <button v-for="p in presets" :key="p" class="prompt-chip" @click="position = p">{{ p }}</button>
          </div>
        </div>
        <div class="hero-panel">
          <div class="hero-panel-title">本次升级</div>
          <div class="check-list">
            <div class="check-row done"><span class="check-dot">✓</span><span>面试官人格矩阵：标准 / 压力面 / 老板面</span></div>
            <div class="check-row done"><span class="check-dot">✓</span><span>中文 / 英文外语口语模式，语音作答与朗读</span></div>
            <div class="check-row done"><span class="check-dot">✓</span><span>摄像头表情/眼神行为分析，纳入终评报告</span></div>
            <div class="check-row done"><span class="check-dot">✓</span><span>一键把整场面试转成简历素材</span></div>
          </div>
        </div>
      </section>

      <div class="card">
        <div class="card-header">
          <span class="card-title">AI 模拟面试</span>
          <span class="tag tag-info">自适应 · 多面试官 · 多模态</span>
        </div>

        <label class="form-label">目标岗位</label>
        <div class="row" style="flex-wrap:nowrap;align-items:flex-end;gap:12px;">
          <div style="flex:1;">
            <input v-model="position" class="form-input" placeholder="例如：前端开发工程师 / 数据分析师" @keyup.enter="start" />
          </div>
          <button class="btn btn-primary" @click="start" :disabled="loading">{{ loading ? '准备中…' : '开始面试' }}</button>
        </div>
        <div class="row" style="margin-top:10px;gap:8px;flex-wrap:wrap;">
          <span class="toolbar-hint">快速选择：</span>
          <button v-for="p in presets" :key="p" class="prompt-chip" @click="position = p">{{ p }}</button>
        </div>

        <!-- 面试配置 -->
        <div class="setup-grid">
          <div class="setup-block">
            <div class="setup-label">面试模式</div>
            <div class="seg">
              <button v-for="m in MODES" :key="m.key" class="seg-btn" :class="{ active: mode === m.key }" @click="mode = m.key">{{ m.label }}</button>
            </div>
            <div class="setup-hint">{{ MODES.find(m => m.key === mode)?.hint }}</div>
          </div>
          <div class="setup-block">
            <div class="setup-label">面试官风格</div>
            <div class="seg">
              <button class="seg-btn" :class="{ active: style === 'friendly' }" @click="style = 'friendly'">温和鼓励</button>
              <button class="seg-btn" :class="{ active: style === 'strict' }" @click="style = 'strict'">严厉高标准</button>
            </div>
          </div>
          <div class="setup-block">
            <div class="setup-label">面试语言</div>
            <div class="seg">
              <button class="seg-btn" :class="{ active: lang === 'zh' }" @click="lang = 'zh'">中文</button>
              <button class="seg-btn" :class="{ active: lang === 'en' }" @click="lang = 'en'">English（外语口语）</button>
            </div>
          </div>
          <div class="setup-block">
            <div class="setup-label">摄像头行为分析</div>
            <label class="cam-toggle">
              <input type="checkbox" v-model="webcamEnabled" />
              <span>开启（分析表情 / 眼神 / 出镜，需摄像头权限）</span>
            </label>
            <div class="setup-hint muted">首次使用 HTTPS 时浏览器可能提示证书不受信任，点「高级 → 继续访问」即可（自签证书，连接仍加密）。</div>
          </div>
        </div>

        <div v-if="history.length" style="margin-top:22px;">
          <div class="sources-title">历史面试</div>
          <table class="data-table">
            <thead><tr><th>岗位</th><th>模式</th><th>状态</th><th>总分</th><th>时间</th><th></th></tr></thead>
            <tbody>
              <tr v-for="h in history" :key="h.id">
                <td>{{ h.target_position }}</td>
                <td class="muted">{{ h.mode_label || '标准面试' }}</td>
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
        <div class="row" style="justify-content:space-between;align-items:center;gap:10px;">
          <div style="min-width:0;">
            <span class="card-title">{{ position }}</span>
            <span class="tag tag-gold" style="margin-left:8px;">{{ progress.mode_label }}</span>
            <span class="tag tag-info" style="margin-left:6px;">{{ progress.interviewer }}</span>
            <span v-if="currentQType === 'code'" class="tag tag-warning" style="margin-left:6px;">代码题</span>
            <span v-if="lang === 'en'" class="tag" style="margin-left:6px;">EN</span>
          </div>
          <div class="row" style="gap:8px;align-items:center;flex-wrap:nowrap;">
            <span class="muted" style="white-space:nowrap;">{{ t('q') }} {{ progress.current }}</span>
            <button class="btn btn-ghost btn-sm" @click="exitInterview" title="退出（保留进度）">{{ t('exit') }}</button>
            <button class="btn btn-outline btn-sm" @click="finish" :disabled="thinking || finishing">{{ finishing ? t('generating') : t('finish') }}</button>
          </div>
        </div>
        <div class="progress-bar"><div class="progress-fill" :style="{ width: barWidth }"></div></div>
        <div class="muted" style="font-size:12px;margin-top:6px;">
          {{ t('focus') }}：{{ progress.focus }} · {{ t('adaptive') }}（{{ MIN_Q }}–{{ MAX_Q }}）
        </div>
      </div>

      <div class="interview-body" :class="{ 'with-cam': webcamEnabled }">
        <div class="card chat-stream">
          <template v-for="(tt, i) in transcript" :key="i">
            <div class="bubble-row" :class="tt.role">
              <div class="bubble">
                <div v-if="tt.role === 'interviewer'" class="bubble-name">
                  {{ tt.interviewer }}
                  <span v-if="tt.qtype === 'code'" class="mini-tag">{{ t('codeTag') }}</span>
                  <button v-if="ttsSupported" class="speak-btn" title="朗读问题" @click="speak(tt.content)">🔊</button>
                </div>
                <div class="bubble-text" :class="{ 'code-block': tt.qtype === 'code' }">{{ tt.content }}</div>
              </div>
            </div>
            <div v-if="tt.role === 'candidate' && tt.feedback" class="feedback-card" :class="{ warn: tt.feedback.off_topic || tt.feedback.correction }">
              <div class="fb-head">
                <span class="fb-title">{{ tt.feedback.interviewer || '面试官' }} {{ t('feedback') }}</span>
                <span v-if="tt.feedback.score != null" class="fb-score" :class="scoreClass(tt.feedback.score)">{{ tt.feedback.score }}</span>
              </div>
              <div v-if="tt.feedback.comment" class="fb-line">{{ tt.feedback.comment }}</div>
              <div v-if="tt.feedback.correction" class="fb-line fb-correction">⚠ {{ tt.feedback.correction }}</div>
            </div>
          </template>
          <div v-if="thinking" class="bubble-row interviewer">
            <div class="bubble"><div class="bubble-text muted">{{ t('thinking') }}</div></div>
          </div>
        </div>

        <!-- 摄像头行为分析仪表盘 -->
        <div v-if="webcamEnabled" class="card cam-card">
          <div class="cam-title">行为分析 <span class="muted" style="font-weight:400;">Behavior</span></div>
          <div class="cam-stage">
            <video ref="videoEl" class="cam-video" autoplay playsinline muted></video>
            <div class="cam-badge" :class="behavior.facePresent ? 'ok' : 'off'">{{ behavior.facePresent ? '✓ 出镜' : '未检测到人脸' }}</div>
          </div>
          <div v-if="camError" class="cam-error">{{ camError }}</div>
          <template v-else>
            <div class="cam-now">
              <span class="cam-emoji">{{ exprEmoji(behavior.expression) }}</span>
              <span class="cam-expr">{{ exprLabel(behavior.expression) }}</span>
            </div>
            <div class="cam-metrics">
              <div class="cam-metric"><span>出镜专注</span><b>{{ pct(liveSummary.face_present_ratio) }}</b></div>
              <div class="cam-metric"><span>积极表情</span><b>{{ pct(liveSummary.smile_ratio) }}</b></div>
              <div class="cam-metric"><span>紧张迹象</span><b>{{ pct(liveSummary.tense_ratio) }}</b></div>
            </div>
            <div class="muted" style="font-size:11px;margin-top:8px;">{{ camLoading ? '正在加载分析模型…' : '数据将纳入终评报告' }}</div>
          </template>
        </div>
      </div>

      <div class="card">
        <textarea
          v-model="answer"
          class="form-input"
          :class="{ 'code-input': currentQType === 'code' }"
          :rows="currentQType === 'code' ? 8 : 4"
          :placeholder="currentQType === 'code' ? t('phCode') : t('phText')"
          @keydown.meta.enter="submit"
          @keydown.ctrl.enter="submit"
        ></textarea>
        <div class="row" style="justify-content:space-between;margin-top:10px;align-items:center;gap:8px;flex-wrap:wrap;">
          <div class="row" style="gap:8px;align-items:center;">
            <button v-if="sttSupported" class="btn btn-ghost btn-sm" :class="{ listening }" @click="toggleListen">
              {{ listening ? t('stopRec') : t('voice') }}
            </button>
            <label v-if="ttsSupported" class="auto-read">
              <input type="checkbox" v-model="autoRead" /> {{ t('autoRead') }}
            </label>
            <span v-if="listening" class="muted" style="font-size:12px;">{{ t('listening') }}</span>
          </div>
          <button class="btn btn-primary" @click="submit" :disabled="thinking || !answer.trim()">{{ thinking ? t('submitting') : t('submit') }}</button>
        </div>
      </div>
    </div>

    <!-- 终评报告 -->
    <div v-if="phase === 'report'">
      <div class="card report-head">
        <div>
          <div class="card-title">{{ t('reportTitle') }} · {{ position }}</div>
          <p class="muted" style="margin-top:6px;font-size:13px;">{{ report.summary }}</p>
        </div>
        <div class="score-ring" :style="ringStyle">
          <div class="score-num">{{ report.overall_score ?? '—' }}</div>
          <div class="score-cap">{{ t('overall') }}</div>
        </div>
      </div>

      <div class="card" v-if="report.dimensions?.length">
        <div class="card-header"><span class="card-title">{{ t('dimensions') }}</span></div>
        <div v-for="d in report.dimensions" :key="d.name" class="dim-row">
          <div class="dim-head"><span>{{ d.name }}</span><span class="dim-score">{{ d.score ?? '—' }}</span></div>
          <div class="progress-bar"><div class="progress-fill" :style="{ width: (d.score || 0) + '%' }"></div></div>
          <div class="muted" style="font-size:12px;margin-top:4px;">{{ d.comment }}</div>
        </div>
      </div>

      <!-- 行为分析 -->
      <div class="card" v-if="report.behavior">
        <div class="card-header"><span class="card-title">{{ t('behaviorTitle') }}</span></div>
        <div class="cam-metrics report-behavior">
          <div class="cam-metric"><span>出镜专注</span><b>{{ pct(report.behavior.face_present_ratio) }}</b></div>
          <div class="cam-metric"><span>积极表情</span><b>{{ pct(report.behavior.smile_ratio) }}</b></div>
          <div class="cam-metric"><span>紧张迹象</span><b>{{ pct(report.behavior.tense_ratio) }}</b></div>
          <div class="cam-metric"><span>主要表情</span><b>{{ exprLabel(report.behavior.dominant_expression) }}</b></div>
        </div>
        <div class="muted" style="font-size:12px;margin-top:8px;">{{ report.behavior.summary }}</div>
      </div>

      <div class="card" v-if="report.per_interviewer?.length">
        <div class="card-header"><span class="card-title">{{ t('perInterviewer') }}</span></div>
        <div v-for="p in report.per_interviewer" :key="p.interviewer" class="iv-row">
          <div class="iv-head"><span class="tag tag-info">{{ p.interviewer }}</span><span class="dim-score">{{ p.score ?? '—' }}</span></div>
          <div class="muted" style="font-size:13px;margin-top:4px;">{{ p.comment }}</div>
        </div>
      </div>

      <div class="card grid-2">
        <div v-if="report.strengths?.length">
          <div class="sources-title" style="color:var(--success);">{{ t('strengths') }}</div>
          <ul class="tip-list"><li v-for="(s, i) in report.strengths" :key="i">{{ s }}</li></ul>
        </div>
        <div v-if="report.improvements?.length">
          <div class="sources-title" style="color:var(--danger);">{{ t('improvements') }}</div>
          <ul class="tip-list"><li v-for="(s, i) in report.improvements" :key="i">{{ s }}</li></ul>
        </div>
      </div>

      <!-- 简历素材 -->
      <div class="card">
        <div class="card-header">
          <span class="card-title">{{ t('resumeTitle') }}</span>
          <div class="row" style="gap:8px;">
            <button v-if="resumeMaterial" class="btn btn-ghost btn-sm" @click="copyResume">{{ copied ? '已复制' : '复制' }}</button>
            <button class="btn btn-outline btn-sm" @click="genResume" :disabled="resumeLoading">{{ resumeLoading ? '生成中…' : (resumeMaterial ? '重新生成' : t('genResume')) }}</button>
          </div>
        </div>
        <p v-if="!resumeMaterial && !resumeLoading" class="muted" style="font-size:13px;">{{ t('resumeHint') }}</p>
        <div v-if="resumeMaterial" class="ai-markdown resume-material" v-html="resumeMaterialHtml"></div>
      </div>

      <div class="card">
        <details>
          <summary style="cursor:pointer;color:var(--text-secondary);">{{ t('viewTranscript') }}</summary>
          <div class="chat-stream" style="margin-top:12px;">
            <template v-for="(tt, i) in transcript" :key="i">
              <div class="bubble-row" :class="tt.role">
                <div class="bubble">
                  <div v-if="tt.role === 'interviewer'" class="bubble-name">
                    {{ tt.interviewer }}<span v-if="tt.qtype === 'code'" class="mini-tag">{{ t('codeTag') }}</span>
                  </div>
                  <div class="bubble-text" :class="{ 'code-block': tt.qtype === 'code' }">{{ tt.content }}</div>
                </div>
              </div>
              <div v-if="tt.role === 'candidate' && tt.feedback" class="feedback-card" :class="{ warn: tt.feedback.off_topic || tt.feedback.correction }">
                <div class="fb-head">
                  <span class="fb-title">{{ tt.feedback.interviewer || '面试官' }} {{ t('feedback') }}</span>
                  <span v-if="tt.feedback.score != null" class="fb-score" :class="scoreClass(tt.feedback.score)">{{ tt.feedback.score }}</span>
                </div>
                <div v-if="tt.feedback.comment" class="fb-line">{{ tt.feedback.comment }}</div>
                <div v-if="tt.feedback.correction" class="fb-line fb-correction">⚠ {{ tt.feedback.correction }}</div>
              </div>
            </template>
          </div>
        </details>
      </div>

      <div class="row" style="justify-content:center;margin-top:8px;">
        <button class="btn btn-primary" @click="reset">{{ t('again') }}</button>
      </div>
    </div>

    <div v-if="error" class="card"><div class="empty-state" style="color:var(--danger);">{{ error }}</div></div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { useRoute } from 'vue-router'
import api from '../../api'
import { crossPortRedirect, HTTPS_PORT } from '../../utils/portBridge'
import { renderAiMarkdown } from '../../utils/markdown'

const route = useRoute()
const presets = ['前端开发工程师', '后端开发工程师', '数据分析师', '产品经理', '人力资源专员']
const MIN_Q = 4
const MAX_Q = 10
const MODES = [
  { key: 'standard', label: '标准面试', hint: 'HR / 专业 / 业务总监依次提问，节奏平稳。' },
  { key: 'pressure', label: '压力面试', hint: '节奏快、追问犀利，针对漏洞穷追不舍，考察抗压。' },
  { key: 'boss', label: '老板面试', hint: '以老板/创始人视角发问，关注业务价值与格局。' },
]

const phase = ref<'setup' | 'interview' | 'report'>('setup')
const position = ref('')
const mode = ref('standard')
const style = ref<'friendly' | 'strict'>('friendly')
const lang = ref<'zh' | 'en'>('zh')
const webcamEnabled = ref(false)
const sessionId = ref<number | null>(null)
const transcript = ref<any[]>([])
const answer = ref('')
const currentQType = ref<'text' | 'code'>('text')
const progress = ref<any>({ current: 1, min: MIN_Q, max: MAX_Q, interviewer: '', focus: '', mode_label: '标准面试' })
const report = ref<any>({})
const loading = ref(false)
const thinking = ref(false)
const finishing = ref(false)
const error = ref('')
const history = ref<any[]>([])
/** HTTP 9178 下浏览器禁用摄像头/麦克风；自动跳到 HTTPS 9443，并携带 token 交接，避免在 9443 掉登录态 */
function ensureSecureContext() {
  if (typeof window === 'undefined') return
  if (window.isSecureContext || location.hostname === 'localhost' || location.hostname === '127.0.0.1') return
  crossPortRedirect('https:', HTTPS_PORT, location.pathname + location.search)
}

/* ---------- 简单中英文案 ---------- */
const I18N: Record<string, Record<string, string>> = {
  q: { zh: '第 · 题', en: 'Q' },
  exit: { zh: '退出', en: 'Exit' },
  finish: { zh: '结束并出报告', en: 'Finish & report' },
  generating: { zh: '生成中…', en: 'Generating…' },
  focus: { zh: '考察维度', en: 'Focus' },
  adaptive: { zh: '自适应题数', en: 'Adaptive' },
  codeTag: { zh: '代码题', en: 'Coding' },
  feedback: { zh: '点评', en: 'feedback' },
  thinking: { zh: '面试官思考中…', en: 'Interviewer is thinking…' },
  phText: { zh: '输入你的回答…（Ctrl/⌘ + Enter 提交，可用🎤语音作答）', en: 'Type your answer… (Ctrl/⌘ + Enter to submit, 🎤 voice supported)' },
  phCode: { zh: '在此编写代码或伪代码…（Ctrl/⌘ + Enter 提交）', en: 'Write code or pseudocode… (Ctrl/⌘ + Enter to submit)' },
  voice: { zh: '🎤 语音作答', en: '🎤 Speak' },
  stopRec: { zh: '🎙 停止录音', en: '🎙 Stop' },
  autoRead: { zh: '自动朗读问题', en: 'Auto read aloud' },
  listening: { zh: '正在听…说完点“停止录音”', en: 'Listening… click Stop when done' },
  submit: { zh: '提交回答', en: 'Submit' },
  submitting: { zh: '提交中…', en: 'Submitting…' },
  reportTitle: { zh: '面试评估报告', en: 'Interview Report' },
  overall: { zh: '综合分', en: 'Overall' },
  dimensions: { zh: '能力维度', en: 'Competency Dimensions' },
  behaviorTitle: { zh: '行为分析（摄像头）', en: 'Behavior Analysis (Webcam)' },
  perInterviewer: { zh: '各面试官评价', en: 'Per-interviewer' },
  strengths: { zh: '表现亮点', en: 'Strengths' },
  improvements: { zh: '改进建议', en: 'Improvements' },
  resumeTitle: { zh: '简历素材', en: 'Resume Material' },
  resumeHint: { zh: '把本场面试中暴露的项目经历、技能与亮点，自动整理成可直接放进简历的 STAR 素材。', en: 'Turn this interview into ready-to-use STAR resume bullets.' },
  genResume: { zh: '生成简历素材', en: 'Generate' },
  viewTranscript: { zh: '查看完整面试记录', en: 'View full transcript' },
  again: { zh: '再来一场', en: 'Start again' },
}
function t(key: string): string {
  return I18N[key]?.[lang.value] ?? I18N[key]?.zh ?? key
}

const barWidth = computed(() => {
  const cur = progress.value.current || 0
  return `${Math.min(100, Math.round((cur / MAX_Q) * 100))}%`
})
const ringStyle = computed(() => {
  const s = report.value.overall_score || 0
  const color = s >= 80 ? 'var(--success)' : s >= 60 ? 'var(--accent-gold)' : 'var(--danger)'
  return { background: `conic-gradient(${color} ${s * 3.6}deg, var(--border-light, #eee) 0deg)` }
})

function scoreClass(s: number) {
  if (s == null) return ''
  return s >= 80 ? 'good' : s >= 60 ? 'mid' : 'bad'
}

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
    const res: any = await api.post('/api/v1/interview/start', {
      target_position: position.value.trim(), job_id: jobId,
      mode: mode.value, style: style.value, language: lang.value,
    })
    if (res.code !== 200) throw new Error(res.message || '发起失败')
    sessionId.value = res.data.session_id
    progress.value = res.data.progress
    currentQType.value = res.data.qtype || 'text'
    transcript.value = [{ role: 'interviewer', interviewer: res.data.progress.interviewer, content: res.data.question, qtype: currentQType.value }]
    phase.value = 'interview'
    if (webcamEnabled.value) startWebcam()
    maybeRead(res.data.question)
  } catch (e: any) {
    error.value = e?.message || '发起面试失败'
  } finally {
    loading.value = false
  }
}

async function submit() {
  if (thinking.value || !answer.value.trim() || !sessionId.value) return
  stopListen()
  thinking.value = true
  error.value = ''
  const myAnswer = answer.value.trim()
  const myIndex = transcript.value.push({ role: 'candidate', content: myAnswer, feedback: null }) - 1
  answer.value = ''
  try {
    const res: any = await api.post(`/api/v1/interview/${sessionId.value}/answer`, { answer: myAnswer, behavior: behaviorSummary() })
    if (res.code !== 200) throw new Error(res.message || '提交失败')
    if (res.data.feedback) transcript.value[myIndex].feedback = res.data.feedback
    if (res.data.done) {
      report.value = res.data.report
      phase.value = 'report'
      stopAll()
    } else {
      progress.value = res.data.progress
      currentQType.value = res.data.qtype || 'text'
      transcript.value.push({ role: 'interviewer', interviewer: res.data.progress.interviewer, content: res.data.question, qtype: currentQType.value })
      maybeRead(res.data.question)
    }
  } catch (e: any) {
    error.value = e?.message || '提交回答失败'
  } finally {
    thinking.value = false
  }
}

async function finish() {
  if (!sessionId.value || finishing.value || thinking.value) return
  if (!window.confirm('确定现在结束面试并生成评估报告吗？')) return
  finishing.value = true
  error.value = ''
  try {
    const res: any = await api.post(`/api/v1/interview/${sessionId.value}/finish`, { behavior: behaviorSummary() })
    if (res.code !== 200) throw new Error(res.message || '生成报告失败')
    report.value = res.data.report
    phase.value = 'report'
    stopAll()
  } catch (e: any) {
    error.value = e?.message || '生成报告失败'
  } finally {
    finishing.value = false
  }
}

function exitInterview() {
  if (!window.confirm('退出当前面试？进度会保留，可在“历史面试”里继续查看。')) return
  stopAll()
  phase.value = 'setup'
  fetchHistory()
}

async function openHistory(id: number) {
  try {
    const res: any = await api.get(`/api/v1/interview/${id}`)
    if (res.code !== 200) return
    const s = res.data
    position.value = s.target_position
    sessionId.value = s.id
    lang.value = s.language === 'en' ? 'en' : 'zh'
    transcript.value = s.transcript || []
    if (s.status === 'finished' && s.report) {
      report.value = s.report
      phase.value = 'report'
    } else {
      const lastIv = [...(s.transcript || [])].reverse().find((tt: any) => tt.role === 'interviewer')
      currentQType.value = lastIv?.qtype || 'text'
      const asked = (s.transcript || []).filter((tt: any) => tt.role === 'interviewer').length
      progress.value = { current: asked, min: MIN_Q, max: MAX_Q, interviewer: lastIv?.interviewer || '', focus: lastIv?.focus || '', mode_label: s.mode_label || '标准面试' }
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
  currentQType.value = 'text'
  resumeMaterial.value = ''
  fetchHistory()
}

async function fetchHistory() {
  try {
    const res: any = await api.get('/api/v1/interview/sessions')
    history.value = res.data || []
  } catch { history.value = [] }
}

function formatTime(tm: string) {
  if (!tm) return ''
  const d = new Date(tm)
  return Number.isNaN(d.getTime()) ? tm : d.toLocaleString('zh-CN', { hour12: false })
}

/* ---------- 简历素材 ---------- */
const resumeMaterial = ref('')
const resumeMaterialHtml = computed(() => renderAiMarkdown(resumeMaterial.value))
const resumeLoading = ref(false)
const copied = ref(false)
async function genResume() {
  if (!sessionId.value || resumeLoading.value) return
  resumeLoading.value = true
  try {
    const res: any = await api.post(`/api/v1/interview/${sessionId.value}/resume_material`)
    if (res.code === 200) resumeMaterial.value = res.data.material || ''
    else error.value = res.message || '生成失败'
  } catch (e: any) {
    error.value = e?.message || '生成简历素材失败'
  } finally {
    resumeLoading.value = false
  }
}
async function copyResume() {
  try {
    await navigator.clipboard.writeText(resumeMaterial.value)
    copied.value = true
    setTimeout(() => (copied.value = false), 1500)
  } catch { /* ignore */ }
}

/* ---------- 语音：朗读（TTS） ---------- */
const ttsSupported = typeof window !== 'undefined' && 'speechSynthesis' in window
const autoRead = ref(false)
function speak(text: string) {
  if (!ttsSupported || !text) return
  try {
    window.speechSynthesis.cancel()
    const u = new SpeechSynthesisUtterance(text)
    u.lang = lang.value === 'en' ? 'en-US' : 'zh-CN'
    u.rate = 1.05
    window.speechSynthesis.speak(u)
  } catch { /* ignore */ }
}
function stopSpeak() {
  if (ttsSupported) { try { window.speechSynthesis.cancel() } catch { /* ignore */ } }
}
function maybeRead(text: string) {
  if (autoRead.value) speak(text)
}

/* ---------- 语音：作答（STT） ---------- */
const SR: any = typeof window !== 'undefined' ? ((window as any).SpeechRecognition || (window as any).webkitSpeechRecognition) : null
const sttSupported = !!SR
const listening = ref(false)
let recognition: any = null
let baseAnswer = ''
function toggleListen() {
  if (listening.value) { stopListen(); return }
  if (!sttSupported) return
  try {
    recognition = new SR()
    recognition.lang = lang.value === 'en' ? 'en-US' : 'zh-CN'
    recognition.continuous = true
    recognition.interimResults = true
    baseAnswer = answer.value ? answer.value + ' ' : ''
    recognition.onresult = (event: any) => {
      let text = ''
      for (let i = event.resultIndex; i < event.results.length; i++) {
        text += event.results[i][0].transcript
      }
      answer.value = (baseAnswer + text).trim()
    }
    recognition.onend = () => { listening.value = false }
    recognition.onerror = () => { listening.value = false }
    recognition.start()
    listening.value = true
  } catch {
    listening.value = false
    error.value = '语音识别启动失败，请检查浏览器麦克风权限。'
  }
}
function stopListen() {
  if (recognition) { try { recognition.stop() } catch { /* ignore */ } }
  listening.value = false
}

/* ---------- 摄像头：行为分析（face-api.js 按需加载） ---------- */
const MODEL_URL = 'https://cdn.jsdelivr.net/npm/@vladmandic/face-api/model/'
const videoEl = ref<HTMLVideoElement | null>(null)
const camError = ref('')
const camLoading = ref(false)
const behavior = ref<{ facePresent: boolean; expression: string }>({ facePresent: false, expression: 'neutral' })
let faceapi: any = null
let mediaStream: MediaStream | null = null
let detectTimer: any = null
const acc = { samples: 0, faceSamples: 0, smileSum: 0, tenseSum: 0, exprCount: {} as Record<string, number> }

const liveSummary = computed(() => buildSummary())
function buildSummary() {
  const s = acc
  const denomFace = s.faceSamples || 1
  let dominant = 'neutral'
  let max = -1
  for (const k in s.exprCount) { if (s.exprCount[k] > max) { max = s.exprCount[k]; dominant = k } }
  return {
    samples: s.samples,
    face_present_ratio: s.samples ? s.faceSamples / s.samples : 0,
    smile_ratio: s.smileSum / denomFace,
    tense_ratio: s.tenseSum / denomFace,
    dominant_expression: dominant,
  }
}
function behaviorSummary() {
  if (!webcamEnabled.value || acc.samples === 0) return undefined
  return buildSummary()
}

async function startWebcam() {
  camError.value = ''
  if (!navigator.mediaDevices?.getUserMedia) {
    camError.value = '浏览器未开放摄像头 API，请确认已用 HTTPS 访问并允许权限。'
    return
  }
  camLoading.value = true
  try {
    mediaStream = await navigator.mediaDevices.getUserMedia({ video: { width: 320, height: 240 }, audio: false })
    await new Promise((r) => setTimeout(r, 50))
    if (videoEl.value) { videoEl.value.srcObject = mediaStream; await videoEl.value.play().catch(() => {}) }
    faceapi = await import('@vladmandic/face-api')
    await faceapi.nets.tinyFaceDetector.loadFromUri(MODEL_URL)
    await faceapi.nets.faceExpressionNet.loadFromUri(MODEL_URL)
    camLoading.value = false
    detectTimer = setInterval(runDetect, 1200)
  } catch (e: any) {
    camLoading.value = false
    camError.value = (e?.name === 'NotAllowedError')
      ? '摄像头权限被拒绝，请在浏览器允许摄像头后重试。'
      : '摄像头启动失败（可能需要 HTTPS 或没有可用摄像头）。'
  }
}
async function runDetect() {
  if (!faceapi || !videoEl.value || videoEl.value.readyState < 2) return
  try {
    const opts = new faceapi.TinyFaceDetectorOptions({ inputSize: 224, scoreThreshold: 0.4 })
    const det = await faceapi.detectSingleFace(videoEl.value, opts).withFaceExpressions()
    acc.samples++
    if (det && det.expressions) {
      acc.faceSamples++
      const ex = det.expressions as Record<string, number>
      let dom = 'neutral'; let m = -1
      for (const k in ex) { if (ex[k] > m) { m = ex[k]; dom = k } }
      acc.exprCount[dom] = (acc.exprCount[dom] || 0) + 1
      acc.smileSum += (ex.happy || 0) + (ex.surprised || 0) * 0.3
      acc.tenseSum += (ex.fearful || 0) + (ex.sad || 0) + (ex.angry || 0) + (ex.disgusted || 0)
      behavior.value = { facePresent: true, expression: dom }
    } else {
      behavior.value = { facePresent: false, expression: behavior.value.expression }
    }
  } catch { /* ignore single frame */ }
}
function stopWebcam() {
  if (detectTimer) { clearInterval(detectTimer); detectTimer = null }
  if (mediaStream) { mediaStream.getTracks().forEach((t) => t.stop()); mediaStream = null }
  if (videoEl.value) videoEl.value.srcObject = null
}
function stopAll() { stopListen(); stopSpeak(); stopWebcam() }

const EXPR_LABEL: Record<string, Record<string, string>> = {
  neutral: { zh: '平静', en: 'Neutral' }, happy: { zh: '愉快', en: 'Happy' },
  sad: { zh: '低落', en: 'Sad' }, angry: { zh: '紧绷', en: 'Angry' },
  fearful: { zh: '紧张', en: 'Nervous' }, disgusted: { zh: '皱眉', en: 'Frowning' },
  surprised: { zh: '惊讶', en: 'Surprised' },
}
const EXPR_EMOJI: Record<string, string> = {
  neutral: '😐', happy: '😊', sad: '😟', angry: '😠', fearful: '😰', disgusted: '😖', surprised: '😮',
}
function exprLabel(k: string) { return EXPR_LABEL[k]?.[lang.value] ?? EXPR_LABEL[k]?.zh ?? k }
function exprEmoji(k: string) { return EXPR_EMOJI[k] ?? '🙂' }
function pct(v: number | undefined) { return v == null ? '—' : Math.round(v * 100) + '%' }

onMounted(() => {
  ensureSecureContext()
  if (route.query.position) position.value = String(route.query.position)
  fetchHistory()
})
onBeforeUnmount(() => { stopAll() })
</script>

<style scoped>
.progress-bar { height: 6px; background: var(--border-light, #eee); border-radius: 4px; margin-top: 10px; overflow: hidden; }
.progress-fill { height: 100%; background: linear-gradient(90deg, var(--accent-sage), var(--accent-vermilion)); border-radius: 4px; transition: width .3s; }

/* 开场配置 */
.setup-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-top: 18px; }
.setup-label { font-size: 13px; font-weight: 600; color: var(--text-secondary); margin-bottom: 8px; }
.setup-hint { font-size: 12px; color: var(--text-tertiary); margin-top: 6px; line-height: 1.5; }
.seg { display: inline-flex; flex-wrap: wrap; gap: 6px; }
.seg-btn { padding: 6px 12px; font-size: 13px; border-radius: 8px; border: 1px solid var(--border-light, #ddd); background: transparent; color: var(--text-secondary); cursor: pointer; transition: all .15s; }
.seg-btn.active { border-color: var(--accent-vermilion); color: var(--accent-vermilion); background: rgba(192,57,43,.06); font-weight: 600; }
.cam-toggle { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; color: var(--text-primary); cursor: pointer; }

/* 进行中布局：聊天 + 摄像头侧栏 */
.interview-body { display: block; }
.interview-body.with-cam { display: grid; grid-template-columns: 1fr 260px; gap: 16px; align-items: start; }
@media (max-width: 860px) { .interview-body.with-cam { grid-template-columns: 1fr; } }

.chat-stream { display: flex; flex-direction: column; gap: 14px; }
.bubble-row { display: flex; }
.bubble-row.candidate { justify-content: flex-end; }
.bubble { max-width: 78%; padding: 12px 14px; border-radius: 12px; line-height: 1.6; }
.bubble-row.interviewer .bubble { background: var(--bg-tertiary, #f4f5f7); border-top-left-radius: 2px; }
.bubble-row.candidate .bubble { background: var(--accent-vermilion); color: var(--bg-primary); border-top-right-radius: 2px; }
.bubble-name { font-size: 12px; font-weight: 600; color: var(--text-secondary); margin-bottom: 4px; display: flex; align-items: center; gap: 6px; }
.bubble-text { white-space: pre-wrap; }
.bubble-text.code-block { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 13px; }
.mini-tag { font-size: 11px; padding: 0 6px; border-radius: 6px; background: var(--accent-gold, #e6b422); color: #fff; }
.speak-btn { border: none; background: transparent; cursor: pointer; font-size: 13px; padding: 0; opacity: .65; }
.speak-btn:hover { opacity: 1; }
.tag-gold { background: rgba(184,134,11,.12); color: var(--accent-gold, #b8860b); }

/* 摄像头仪表盘 */
.cam-card { position: sticky; top: 96px; }
.cam-title { font-size: 14px; font-weight: 700; margin-bottom: 10px; }
.cam-stage { position: relative; border-radius: 10px; overflow: hidden; background: #000; aspect-ratio: 4/3; }
.cam-video { width: 100%; height: 100%; object-fit: cover; transform: scaleX(-1); display: block; }
.cam-badge { position: absolute; left: 8px; bottom: 8px; font-size: 11px; padding: 2px 8px; border-radius: 8px; color: #fff; }
.cam-badge.ok { background: rgba(46,125,50,.85); }
.cam-badge.off { background: rgba(192,57,43,.85); }
.cam-error { font-size: 12px; color: var(--danger, #c0392b); margin-top: 10px; line-height: 1.5; }
.cam-now { display: flex; align-items: center; gap: 8px; margin-top: 12px; }
.cam-emoji { font-size: 26px; }
.cam-expr { font-size: 14px; font-weight: 600; }
.cam-metrics { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 8px; margin-top: 12px; }
.cam-metrics.report-behavior { grid-template-columns: repeat(4, 1fr); }
.cam-metric { background: var(--bg-secondary, #fbfbf9); border: 1px solid var(--border-light, #eee); border-radius: 8px; padding: 8px; text-align: center; }
.cam-metric span { display: block; font-size: 11px; color: var(--text-tertiary); margin-bottom: 4px; }
.cam-metric b { font-size: 16px; }

/* 即时点评卡片 */
.feedback-card { align-self: flex-end; max-width: 78%; margin-top: -6px; padding: 10px 12px; border-radius: 10px; background: var(--bg-secondary, #fbfbf9); border: 1px solid var(--border-light, #eee); border-left: 3px solid var(--accent-sage, #7a9a7e); }
.feedback-card.warn { border-left-color: var(--danger, #c0392b); background: rgba(192,57,43,0.05); }
.fb-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px; }
.fb-title { font-size: 12px; font-weight: 600; color: var(--text-secondary); }
.fb-score { font-size: 12px; font-weight: 700; padding: 1px 8px; border-radius: 8px; }
.fb-score.good { color: var(--success, #2e7d32); background: rgba(46,125,50,.1); }
.fb-score.mid { color: var(--accent-gold, #b8860b); background: rgba(184,134,11,.1); }
.fb-score.bad { color: var(--danger, #c0392b); background: rgba(192,57,43,.1); }
.fb-line { font-size: 13px; line-height: 1.6; color: var(--text-primary); }
.fb-correction { color: var(--danger, #c0392b); margin-top: 4px; }

.code-input { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 13px; }
.auto-read { font-size: 12px; color: var(--text-secondary); display: inline-flex; align-items: center; gap: 4px; cursor: pointer; }
.btn-sm { padding: 4px 10px; font-size: 12px; }
.btn-ghost { background: transparent; border: 1px solid var(--border-light, #ddd); color: var(--text-secondary); }
.btn-ghost.listening { border-color: var(--accent-vermilion); color: var(--accent-vermilion); }
.btn-outline { background: transparent; border: 1px solid var(--accent-vermilion); color: var(--accent-vermilion); }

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
.resume-material { font-size: 13px; line-height: 1.7; background: var(--bg-secondary, #fbfbf9); border: 1px solid var(--border-light, #eee); border-radius: 10px; padding: 14px; margin-top: 10px; color: var(--text-primary); }

/* 窄屏：开场配置、报告双栏、行为指标塌缩为单/双列 */
@media (max-width: 768px) {
  .setup-grid { grid-template-columns: 1fr; }
  .grid-2 { grid-template-columns: 1fr; gap: 16px; }
  .cam-metrics.report-behavior { grid-template-columns: repeat(2, 1fr); }
  .bubble, .feedback-card { max-width: 92%; }
  .report-head { flex-wrap: wrap; gap: 12px; }
}
@media (max-width: 420px) {
  .cam-metrics { grid-template-columns: 1fr 1fr; }
}
</style>
