<template>
  <div class="insights-page">
    <section class="insights-intro card">
      <div>
        <div class="eyebrow">CAREERLOOP CROSS-PLATFORM INSIGHT</div>
        <h2>学生成长洞察</h2>
        <p>把学生的小程序成长证据与网站真实岗位市场对照，形成“发现缺口—下发任务—持续回传”的就业指导闭环。</p>
      </div>
      <div class="source-legend">
        <span><i class="dot careerloop"></i>CareerLoop 成长护照</span>
        <span><i class="dot market"></i>网站真实岗位库</span>
      </div>
    </section>

    <div class="workspace">
      <aside class="card student-panel">
        <div class="card-header">
          <span class="card-title">已连接学生</span>
          <button class="btn btn-sm" :disabled="studentsLoading || sending" @click="loadStudents">刷新</button>
        </div>
        <input v-model="keyword" class="form-input" :disabled="sending || studentsLoading" placeholder="搜索姓名、专业、方向" @keyup.enter="loadStudents" />
        <div v-if="!studentsLoading && studentTotal" class="student-list-meta">
          <span>已加载 {{ students.length }} / {{ studentTotal }} 名学生</span>
          <strong v-if="studentListTruncated">当前仅展示最近连接的 200 人，请输入关键词缩小范围。</strong>
        </div>
        <div v-if="studentsLoading" class="panel-state">读取连接关系中…</div>
        <div v-else-if="!students.length" class="panel-state">
          暂无已连接学生。学生需先在网站成长护照中输入小程序连接码。
        </div>
        <button
          v-for="student in students"
          :key="student.websiteUserId"
          class="student-item"
          :class="{ active: selectedId === student.websiteUserId }"
          :disabled="sending"
          @click="selectStudent(student.websiteUserId)"
        >
          <span class="student-avatar">{{ (student.nickname || student.username || '学').slice(0, 1) }}</span>
          <span class="student-copy">
            <strong>{{ student.nickname || student.username }}</strong>
            <small>{{ student.major || student.targetPosition || '画像待完善' }}</small>
          </span>
          <span class="linked-mark" title="已连接 CareerLoop"></span>
        </button>
      </aside>

      <main class="student-detail">
        <section v-if="!selectedId && !studentsLoading" class="card empty-detail">
          <div class="empty-icon">◎</div>
          <h3>选择一名已连接学生</h3>
          <p>系统只使用服务端账号映射，不接受浏览器提交 CareerLoop 学生 ID。</p>
        </section>

        <section v-else-if="analysisLoading" class="card empty-detail">
          <div class="empty-icon">◌</div>
          <h3>正在汇合成长证据与岗位市场</h3>
        </section>

        <template v-else-if="analysis">
          <section class="student-head card">
            <div>
              <div class="student-title-row">
                <h3>{{ user.nickname || user.username }}</h3>
                <span class="tag tag-success">已连接 CareerLoop</span>
              </div>
              <p>{{ [user.major, passport.targetRole || user.targetPosition, passport.currentStage].filter(Boolean).join(' · ') || '画像待完善' }}</p>
            </div>
            <div class="sync-meta">
              <span>护照源更新 {{ formatTime(passport.sourceUpdatedAt || passport.updatedAt) }}</span>
              <span>网站读取 {{ formatTime(analysis.fetchedAt) }}</span>
            </div>
          </section>

          <section class="metric-grid">
            <div class="card metric-card">
              <div class="metric-source">CareerLoop</div>
              <div class="metric-value accent">{{ percent(passport.readiness?.overall) }}</div>
              <div class="metric-label">成长准备度</div>
            </div>
            <div class="card metric-card">
              <div class="metric-source">真实岗位库</div>
              <div class="metric-value">{{ percent(market.coverage) }}</div>
              <div class="metric-label">技能市场覆盖</div>
            </div>
            <div class="card metric-card">
              <div class="metric-source">确定性分析</div>
              <div class="metric-value">{{ market.analyzedJobs || 0 }}</div>
              <div class="metric-label">岗位样本数</div>
            </div>
            <div class="card metric-card">
              <div class="metric-source">跨端闭环</div>
              <div class="metric-value">{{ passport.openTasks?.length || 0 }}</div>
              <div class="metric-label">小程序待办</div>
            </div>
          </section>

          <section class="analysis-grid">
            <div class="card">
              <div class="card-header">
                <span class="card-title">准备度结构</span>
                <span class="tag tag-info">CareerLoop 证据</span>
              </div>
              <div v-if="passport.readiness?.dimensions?.length" class="readiness-list">
                <div v-for="item in passport.readiness.dimensions" :key="item.key" class="readiness-row">
                  <div><span>{{ item.label }}</span><strong>{{ percent(item.value) }}</strong></div>
                  <div class="bar-track"><div class="bar-fill" :style="{ width: `${item.value || 0}%` }"></div></div>
                </div>
              </div>
              <p v-else class="muted empty-copy">护照暂未提供准备度分项。</p>
            </div>

            <div class="card">
              <div class="card-header">
                <span class="card-title">岗位技能缺口</span>
                <span class="tag tag-info">DWD 真实岗位</span>
              </div>
              <p v-if="market.status === 'no_job_data'" class="muted empty-copy">
                岗位库没有可分析样本，系统不会生成推测性缺口。
              </p>
              <div v-else-if="market.skillGaps?.length" class="gap-list">
                <button
                  v-for="item in market.skillGaps"
                  :key="item.skill"
                  class="gap-item"
                  :class="{ selected: form.skill === item.skill }"
                  @click="chooseGap(item)"
                >
                  <span>{{ item.skill }}</span>
                  <strong>{{ item.count }} 岗提及</strong>
                </button>
              </div>
              <p v-else class="muted empty-copy">当前岗位样本未发现明确技能缺口。</p>
              <div class="method">{{ market.method }}</div>
            </div>
          </section>

          <section class="analysis-grid action-grid">
            <div class="card">
              <div class="card-header">
                <span class="card-title">下发成长任务</span>
                <span class="tag">进入 CareerLoop 今日任务</span>
              </div>
              <template v-if="market.skillGaps?.length">
                <div class="form-row">
                  <div class="form-group">
                    <label class="form-label">基于真实缺口</label>
                    <select v-model="form.skill" class="form-input" @change="resetTaskCopy">
                      <option v-for="item in market.skillGaps" :key="item.skill" :value="item.skill">
                        {{ item.skill }}（{{ item.count }} 岗提及）
                      </option>
                    </select>
                  </div>
                  <div class="form-group">
                    <label class="form-label">优先级</label>
                    <select v-model="form.priority" class="form-input">
                      <option value="HIGH">高</option>
                      <option value="MEDIUM">中</option>
                      <option value="LOW">低</option>
                    </select>
                  </div>
                  <div class="form-group">
                    <label class="form-label">完成日期</label>
                    <input v-model="form.dueDate" class="form-input" type="date" />
                  </div>
                </div>
                <div class="form-group">
                  <label class="form-label">任务标题</label>
                  <input v-model="form.title" class="form-input" maxlength="160" />
                </div>
                <div class="form-group">
                  <label class="form-label">任务说明</label>
                  <textarea v-model="form.description" class="form-input task-textarea" maxlength="500"></textarea>
                </div>
                <div class="evidence-box">
                  <strong>证据凭据</strong>
                  <span>{{ evidenceText }}</span>
                </div>
                <button class="btn btn-primary send-btn" :disabled="sending || !form.skill || !form.dueDate" @click="sendIntervention">
                  {{ sending ? '正在下发…' : '下发到 CareerLoop' }}
                </button>
                <p v-if="sendNotice" class="success-text">{{ sendNotice }}</p>
                <p v-if="sendError" class="error-text">{{ sendError }}</p>
              </template>
              <p v-else class="muted empty-copy">只有真实岗位分析产生缺口后，才能下发有证据的成长任务。</p>
            </div>

            <div class="card">
              <div class="card-header"><span class="card-title">小程序执行回传</span></div>
              <div v-if="taskHistory.length" class="history-list">
                <div v-for="(task, index) in taskHistory" :key="task.taskId || task.id || index" class="history-item">
                  <span class="history-dot"></span>
                  <div>
                    <strong>{{ task.title || task.name || task.skill || '成长任务' }}</strong>
                    <p>{{ task.status || task.description || '等待学生在 CareerLoop 完成' }}</p>
                  </div>
                </div>
              </div>
              <p v-else class="muted empty-copy">
                下发后的任务状态会随 CareerLoop 护照回传，形成可追踪的指导闭环。
              </p>
            </div>
          </section>
        </template>

        <p v-if="pageError" class="error-text page-error">{{ pageError }}</p>
      </main>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import api from '../../api'

const students = ref<any[]>([])
const studentsLoading = ref(false)
const studentTotal = ref(0)
const studentListTruncated = ref(false)
const selectedId = ref<number | null>(null)
const analysisLoading = ref(false)
const analysis = ref<any>(null)
const keyword = ref('')
const pageError = ref('')
const sending = ref(false)
const sendNotice = ref('')
const sendError = ref('')
let analysisRequestVersion = 0

const form = reactive({
  skill: '',
  title: '',
  description: '',
  priority: 'HIGH',
  dueDate: '',
})

const user = computed(() => analysis.value?.websiteUser || {})
const passport = computed(() => analysis.value?.passport || {})
const market = computed(() => analysis.value?.market || {})
const taskHistory = computed(() => {
  const seen = new Set<string>()
  return [
    ...(passport.value.openTasks || []),
    ...(passport.value.recentInterventions || []),
  ].filter((task: any) => {
    const key = task?.taskId != null
      ? `task:${task.taskId}`
      : `fallback:${task?.title || ''}|${task?.dueDate || ''}|${task?.status || ''}`
    if (seen.has(key)) return false
    seen.add(key)
    return true
  }).slice(0, 8)
})
const selectedGap = computed(() =>
  (market.value.skillGaps || []).find((item: any) => item.skill === form.skill)
)
const evidenceText = computed(() => {
  const gap = selectedGap.value
  if (!gap) return '等待选择技能缺口'
  return `真实岗位样本 ${market.value.analyzedJobs || 0} 个，其中 ${gap.count || 0} 个岗位提及 ${gap.skill}`
})

function apiMessage(err: any, fallback: string) {
  return err?.response?.data?.detail || err?.response?.data?.message || err?.message || fallback
}

function percent(value: unknown) {
  const number = Number(value)
  return Number.isFinite(number) ? `${Math.round(number)}%` : '—'
}

function formatTime(value: string | null | undefined) {
  if (!value) return '暂无'
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleString('zh-CN', { hour12: false, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

async function loadStudents() {
  if (sending.value || studentsLoading.value) return
  studentsLoading.value = true
  pageError.value = ''
  try {
    const response: any = await api.get('/api/v1/admin/careerloop/students', {
      params: { q: keyword.value.trim(), limit: 200 },
    })
    students.value = response?.data?.items || []
    studentTotal.value = Number(response?.data?.total ?? students.value.length)
    studentListTruncated.value = Boolean(
      response?.data?.truncated ?? studentTotal.value > students.value.length
    )
    if (selectedId.value && !students.value.some(item => item.websiteUserId === selectedId.value)) {
      selectedId.value = null
      analysis.value = null
    }
    if (!selectedId.value && students.value.length) {
      await selectStudent(students.value[0].websiteUserId)
    }
  } catch (err: any) {
    pageError.value = apiMessage(err, '已连接学生列表读取失败')
  } finally {
    studentsLoading.value = false
  }
}

async function selectStudent(id: number) {
  if (sending.value && selectedId.value !== id) return false
  const requestVersion = ++analysisRequestVersion
  selectedId.value = id
  analysisLoading.value = true
  analysis.value = null
  pageError.value = ''
  sendNotice.value = ''
  sendError.value = ''
  try {
    const response: any = await api.get(`/api/v1/admin/careerloop/students/${id}/analysis`)
    if (requestVersion !== analysisRequestVersion || selectedId.value !== id) return false
    analysis.value = response?.data || null
    applySuggestion()
    return true
  } catch (err: any) {
    if (requestVersion !== analysisRequestVersion || selectedId.value !== id) return false
    pageError.value = apiMessage(err, '学生成长分析读取失败')
    return false
  } finally {
    if (requestVersion === analysisRequestVersion) analysisLoading.value = false
  }
}

function applySuggestion() {
  const suggestion = analysis.value?.suggestedIntervention
  const firstGap = analysis.value?.market?.skillGaps?.[0]
  form.skill = suggestion?.skill || firstGap?.skill || ''
  form.title = suggestion?.title || (form.skill ? `完成一项「${form.skill}」能力补强任务` : '')
  form.description = suggestion?.description || (form.skill ? `围绕目标岗位完成一次可验证的 ${form.skill} 练习，并在 CareerLoop 留下成果证据。` : '')
  form.priority = suggestion?.priority || 'HIGH'
  form.dueDate = suggestion?.dueDate || ''
}

function chooseGap(item: any) {
  form.skill = item.skill
  resetTaskCopy()
}

function resetTaskCopy() {
  if (!form.skill) return
  form.title = `完成一项「${form.skill}」能力补强任务`
  form.description = `围绕目标岗位完成一次可验证的 ${form.skill} 练习，并在 CareerLoop 留下成果证据。`
  sendNotice.value = ''
  sendError.value = ''
}

async function sendIntervention() {
  if (!selectedId.value || sending.value) return
  const targetId = selectedId.value
  sending.value = true
  sendNotice.value = ''
  sendError.value = ''
  try {
    const response: any = await api.post(`/api/v1/admin/careerloop/students/${targetId}/interventions`, {
      skill: form.skill,
      title: form.title,
      description: form.description,
      priority: form.priority,
      dueDate: form.dueDate,
    })
    if (selectedId.value === targetId) {
      const refreshed = await selectStudent(targetId)
      const alreadyExists = response?.data?.careerloop?.created === false
      sendNotice.value = refreshed
        ? (alreadyExists
            ? '相同成长任务已存在，未重复下发；执行状态已刷新。'
            : '任务已下发，并已刷新 CareerLoop 执行状态。')
        : (alreadyExists
            ? '相同成长任务已存在，但执行状态刷新失败，请稍后重试。'
            : '任务已下发，但执行状态刷新失败，请稍后重试。')
    }
  } catch (err: any) {
    sendError.value = apiMessage(err, '成长任务下发失败，请稍后重试')
  } finally {
    sending.value = false
  }
}

onMounted(loadStudents)
</script>

<style scoped>
.insights-page { max-width: 1500px; margin: 0 auto; }
.insights-intro { display: flex; justify-content: space-between; align-items: center; gap: 28px; border-top: 3px solid var(--accent-indigo); }
.insights-intro h2 { margin: 6px 0 8px; font-family: var(--font-serif); font-size: 26px; }
.insights-intro p { margin: 0; color: var(--text-secondary); line-height: 1.7; }
.eyebrow { font-size: 11px; letter-spacing: .15em; color: var(--accent-indigo); font-weight: 700; }
.source-legend { display: flex; flex-direction: column; gap: 9px; min-width: 180px; font-size: 12px; color: var(--text-secondary); }
.dot { display: inline-block; width: 8px; height: 8px; margin-right: 8px; }
.dot.careerloop { background: var(--accent-indigo); }
.dot.market { background: var(--accent-gold); }
.workspace { display: grid; grid-template-columns: 280px minmax(0, 1fr); gap: 22px; align-items: start; }
.student-panel { position: sticky; top: 20px; max-height: calc(100vh - 40px); overflow: auto; }
.panel-state { padding: 28px 6px; color: var(--text-tertiary); font-size: 13px; line-height: 1.7; }
.student-list-meta { display: flex; flex-direction: column; gap: 4px; padding: 8px 2px 5px; color: var(--text-tertiary); font-size: 11px; line-height: 1.5; }
.student-list-meta strong { color: var(--accent-vermilion); font-weight: 500; }
.student-item { width: 100%; display: flex; align-items: center; gap: 10px; padding: 12px 8px; border: 0; border-bottom: 1px solid var(--border-light); background: transparent; color: var(--text-primary); text-align: left; cursor: pointer; }
.student-item:hover, .student-item.active { background: var(--bg-secondary); }
.student-item:disabled { cursor: wait; opacity: .72; }
.student-item.active { border-left: 3px solid var(--accent-indigo); padding-left: 9px; }
.student-avatar { width: 34px; height: 34px; display: grid; place-items: center; flex: 0 0 auto; border: 1px solid var(--border-color); color: var(--accent-indigo); font-family: var(--font-serif); }
.student-copy { display: flex; flex-direction: column; min-width: 0; flex: 1; }
.student-copy strong { font-size: 13px; overflow: hidden; text-overflow: ellipsis; }
.student-copy small { margin-top: 4px; color: var(--text-tertiary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.linked-mark { width: 7px; height: 7px; border-radius: 50%; background: var(--success); }
.student-detail { min-width: 0; }
.empty-detail { min-height: 320px; display: grid; place-items: center; align-content: center; text-align: center; }
.empty-detail h3 { margin: 12px 0 7px; }
.empty-detail p { color: var(--text-tertiary); font-size: 13px; }
.empty-icon { color: var(--accent-indigo); font-size: 30px; }
.student-head { display: flex; align-items: center; justify-content: space-between; gap: 20px; }
.student-head h3 { margin: 0; font-size: 21px; }
.student-head p { margin: 8px 0 0; color: var(--text-tertiary); }
.student-title-row { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.sync-meta { display: flex; flex-direction: column; gap: 5px; text-align: right; color: var(--text-tertiary); font-size: 11px; }
.metric-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; margin-bottom: 20px; }
.metric-card { text-align: left; margin: 0; }
.metric-source { font-size: 10px; letter-spacing: .12em; color: var(--text-tertiary); text-transform: uppercase; }
.metric-value { margin: 12px 0 5px; font-size: 30px; font-family: var(--font-serif); font-weight: 600; }
.metric-value.accent { color: var(--accent-indigo); }
.metric-label { color: var(--text-secondary); font-size: 12px; }
.analysis-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }
.readiness-row { margin-bottom: 16px; }
.readiness-row > div:first-child { display: flex; justify-content: space-between; margin-bottom: 7px; font-size: 13px; }
.bar-track { height: 7px; background: var(--bg-secondary); }
.bar-fill { height: 100%; background: linear-gradient(90deg, var(--accent-indigo), var(--accent-sage)); }
.gap-list { display: flex; flex-wrap: wrap; gap: 8px; }
.gap-item { display: flex; flex-direction: column; gap: 4px; padding: 9px 11px; border: 1px solid var(--border-color); background: var(--bg-primary); cursor: pointer; text-align: left; }
.gap-item:hover, .gap-item.selected { border-color: var(--accent-indigo); background: var(--bg-secondary); }
.gap-item strong { color: var(--text-tertiary); font-size: 10px; font-weight: 500; }
.method { margin-top: 18px; padding-top: 12px; border-top: 1px solid var(--border-light); color: var(--text-tertiary); font-size: 11px; }
.action-grid { margin-top: 20px; grid-template-columns: 1.2fr .8fr; }
.form-row { display: grid; grid-template-columns: 1.3fr .65fr .8fr; gap: 12px; }
.form-group { margin-bottom: 14px; }
.task-textarea { min-height: 88px; resize: vertical; font-family: inherit; line-height: 1.6; }
.evidence-box { display: flex; gap: 12px; padding: 11px 12px; margin: 2px 0 16px; background: var(--bg-secondary); border-left: 3px solid var(--accent-gold); font-size: 12px; line-height: 1.6; }
.evidence-box span { color: var(--text-secondary); }
.send-btn { width: 100%; justify-content: center; }
.success-text { color: var(--success); font-size: 12px; margin: 12px 0 0; }
.error-text { color: var(--danger); font-size: 12px; margin: 12px 0 0; }
.page-error { padding: 12px 14px; border: 1px solid var(--danger); background: var(--bg-primary); }
.history-item { display: flex; gap: 11px; padding: 12px 0; border-bottom: 1px solid var(--border-light); }
.history-item:last-child { border-bottom: 0; }
.history-dot { width: 8px; height: 8px; flex: 0 0 auto; margin-top: 5px; background: var(--accent-sage); }
.history-item strong { font-size: 13px; }
.history-item p { margin: 4px 0 0; color: var(--text-tertiary); font-size: 11px; line-height: 1.5; }
.empty-copy { line-height: 1.7; font-size: 13px; }
@media (max-width: 1200px) {
  .metric-grid { grid-template-columns: repeat(2, 1fr); }
  .analysis-grid, .action-grid { grid-template-columns: 1fr; }
}
@media (max-width: 850px) {
  .insights-intro, .student-head { align-items: flex-start; flex-direction: column; }
  .sync-meta { text-align: left; }
  .workspace { grid-template-columns: 1fr; }
  .student-panel { position: static; max-height: 360px; }
  .form-row { grid-template-columns: 1fr; }
}
</style>
