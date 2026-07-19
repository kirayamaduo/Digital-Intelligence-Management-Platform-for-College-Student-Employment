<template>
  <div class="passport-page">
    <section class="card passport-hero">
      <div>
        <div class="eyebrow">智绘职路 CAREERLOOP · 求职工作台</div>
        <h2>成长护照</h2>
        <p>把小程序中的持续成长证据带到网站，用真实岗位市场验证你的下一步。</p>
      </div>
      <div class="source-badge" :class="{ online: linked }">
        <span class="status-dot" :class="{ inactive: !linked }"></span>
        {{ linked ? '跨端数据已连接' : '等待连接 CareerLoop' }}
      </div>
    </section>

    <section v-if="loading" class="card state-panel">
      <div class="state-icon">◌</div>
      <div class="state-title">正在读取成长护照</div>
      <p class="state-copy">CareerLoop 与岗位市场数据正在安全汇合。</p>
    </section>

    <section v-else-if="loadFailed" class="card state-panel">
      <div class="state-icon">!</div>
      <div class="state-title">跨端服务暂时不可用</div>
      <p class="state-copy">{{ error }}</p>
      <button class="btn btn-primary btn-sm" @click="loadAnalysis">重新读取</button>
    </section>

    <section v-else-if="!linked" class="link-layout">
      <div class="card link-card">
        <div class="card-header">
          <span class="card-title">用 8 位连接码建立账号关联</span>
          <span class="tag tag-info">一次性验证</span>
        </div>
        <p class="muted link-copy">
          在 CareerLoop 小程序打开「我的 → 连接网站」，获取连接码后填入这里。网站不会要求你填写小程序账号 ID。
        </p>
        <label class="form-label" for="careerloop-code">8 位连接码</label>
        <div class="code-row">
          <input
            id="careerloop-code"
            v-model="linkCode"
            class="form-input code-input"
            maxlength="8"
            inputmode="numeric"
            autocomplete="one-time-code"
            placeholder="例如 12345678"
            @input="sanitizeCode"
            @keyup.enter="linkAccount"
          />
          <button class="btn btn-primary" :disabled="linking || linkCode.length !== 8" @click="linkAccount">
            {{ linking ? '验证中…' : '连接 CareerLoop' }}
          </button>
        </div>
        <p v-if="error" class="error-text">{{ error }}</p>
      </div>

      <div class="card safety-card">
        <div class="card-header"><span class="card-title">数据边界</span></div>
        <div class="safety-item"><strong>连接码</strong><span>只用于一次身份确认</span></div>
        <div class="safety-item"><strong>成长证据</strong><span>来自 CareerLoop 服务端护照</span></div>
        <div class="safety-item"><strong>市场分析</strong><span>来自网站真实岗位库，不由 AI 编造</span></div>
      </div>
    </section>

    <template v-else>
      <section class="source-strip">
        <div>
          <span class="status-dot"></span>
          <strong>{{ passport.source || 'CareerLoop' }}</strong>
          <span class="muted">成长证据来源</span>
        </div>
        <div class="source-time">
          源数据更新 {{ formatTime(passport.sourceUpdatedAt || passport.updatedAt) }}
          <span>·</span>
          本次同步 {{ formatTime(analysis.fetchedAt) }}
        </div>
        <button class="btn btn-sm" :disabled="loading || unlinking" @click="loadAnalysis">刷新</button>
        <button class="btn btn-sm unlink-button" :disabled="unlinking || loading" @click="unlinkAccount">
          {{ unlinking ? '解除中…' : '解除连接' }}
        </button>
      </section>

      <section class="stat-grid">
        <div class="stat-card">
          <div class="stat-value accent">{{ displayPercent(readiness.overall) }}</div>
          <div class="stat-label">CareerLoop 求职准备度</div>
        </div>
        <div class="stat-card">
          <div class="stat-value">{{ displayPercent(market.coverage) }}</div>
          <div class="stat-label">真实岗位技能覆盖</div>
        </div>
        <div class="stat-card">
          <div class="stat-value">{{ market.analyzedJobs ?? 0 }}</div>
          <div class="stat-label">本次分析岗位样本</div>
        </div>
        <div class="stat-card">
          <div class="stat-value">{{ passport.openTasks?.length || 0 }}</div>
          <div class="stat-label">CareerLoop 待办任务</div>
        </div>
      </section>

      <section class="passport-grid">
        <div class="card">
          <div class="card-header">
            <span class="card-title">护照概览</span>
            <span class="tag tag-success">来源可追溯</span>
          </div>
          <dl class="profile-list">
            <div><dt>姓名</dt><dd>{{ passport.displayName || '未提供' }}</dd></div>
            <div><dt>学历</dt><dd>{{ educationText(passport.education) }}</dd></div>
            <div><dt>当前阶段</dt><dd>{{ passport.currentStage || '未提供' }}</dd></div>
            <div><dt>目标岗位</dt><dd>{{ passport.targetRole || market.direction || '未提供' }}</dd></div>
          </dl>
          <div v-if="readiness.dimensions?.length" class="dimension-list">
            <div v-for="item in readiness.dimensions" :key="item.key" class="dimension-row">
              <div><span>{{ item.label }}</span><strong>{{ displayPercent(item.value) }}</strong></div>
              <div class="progress-bar"><div class="progress-fill" :style="{ width: `${item.value || 0}%` }"></div></div>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <span class="card-title">岗位市场验证</span>
            <span class="tag tag-info">真实 DWD 岗位库</span>
          </div>
          <template v-if="market.status === 'no_job_data'">
            <p class="empty-copy">岗位库当前没有可分析样本，因此不展示推测性结论。</p>
          </template>
          <template v-else>
            <p class="market-note">
              面向「{{ market.direction || '当前求职方向' }}」分析 {{ market.analyzedJobs }} 个岗位；
              下列技能是岗位要求与你现有护照证据之间的确定性缺口。
            </p>
            <div v-if="market.skillGaps?.length" class="skill-cloud">
              <span v-for="item in market.skillGaps" :key="item.skill" class="skill-chip gap">
                {{ item.skill }} <small>{{ item.count }} 岗提及</small>
              </span>
            </div>
            <p v-else class="empty-copy">当前样本未发现明确技能缺口。</p>
          </template>
          <div class="method-note">{{ market.method }}</div>
        </div>
      </section>

      <section class="passport-grid">
        <div class="card">
          <div class="card-header"><span class="card-title">已沉淀技能证据</span></div>
          <div v-if="passport.skills?.length" class="skill-cloud">
            <span v-for="item in passport.skills" :key="item.name" class="skill-chip">
              {{ item.name }}<small v-if="item.level != null"> {{ item.level }}</small>
            </span>
          </div>
          <p v-else class="empty-copy">CareerLoop 暂未沉淀技能证据。</p>
        </div>

        <div class="card">
          <div class="card-header"><span class="card-title">跨端成长闭环</span></div>
          <div v-if="passport.openTasks?.length || passport.recentInterventions?.length" class="task-list">
            <div v-for="(task, index) in visibleTasks" :key="task.taskId || task.id || index" class="task-item">
              <span class="task-mark"></span>
              <div>
                <strong>{{ task.title || task.name || task.skill || '成长任务' }}</strong>
                <p>{{ task.description || task.status || '已由高校就业端下发至 CareerLoop' }}</p>
              </div>
            </div>
          </div>
          <p v-else class="empty-copy">高校端下发的成长任务会在这里形成可追踪闭环。</p>
        </div>
      </section>

      <p v-if="error" class="error-text">{{ error }}</p>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import api from '../../api'

const loading = ref(true)
const linking = ref(false)
const unlinking = ref(false)
const linkCode = ref('')
const error = ref('')
const loadFailed = ref(false)
const analysis = ref<any>({ linked: false })
let analysisRequestVersion = 0

const linked = computed(() => Boolean(analysis.value?.linked))
const passport = computed(() => analysis.value?.passport || {})
const market = computed(() => analysis.value?.market || {})
const readiness = computed(() => passport.value?.readiness || {})
const visibleTasks = computed(() => {
  const seen = new Set<string>()
  return [
    ...(passport.value?.openTasks || []),
    ...(passport.value?.recentInterventions || []),
  ].filter((task: any) => {
    const key = task?.taskId != null
      ? `task:${task.taskId}`
      : `fallback:${task?.title || ''}|${task?.dueDate || ''}|${task?.status || ''}`
    if (seen.has(key)) return false
    seen.add(key)
    return true
  }).slice(0, 6)
})

function sanitizeCode() {
  linkCode.value = linkCode.value.replace(/\D/g, '').slice(0, 8)
}

function apiMessage(err: any, fallback: string) {
  return err?.response?.data?.detail || err?.response?.data?.message || err?.message || fallback
}

function displayPercent(value: unknown) {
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

function educationText(value: any) {
  if (!value) return '未提供'
  if (typeof value === 'string') return value
  return [value.school, value.major, value.degree, value.graduationYear]
    .filter(Boolean)
    .join(' · ') || '未提供'
}

async function loadAnalysis() {
  if (unlinking.value) return
  const requestVersion = ++analysisRequestVersion
  loading.value = true
  error.value = ''
  loadFailed.value = false
  try {
    const response: any = await api.get('/api/v1/careerloop/analysis')
    if (requestVersion === analysisRequestVersion) {
      analysis.value = response?.data || { linked: false }
    }
  } catch (err: any) {
    if (requestVersion === analysisRequestVersion) {
      error.value = apiMessage(err, '成长护照暂时无法读取，请稍后重试')
      loadFailed.value = true
    }
  } finally {
    if (requestVersion === analysisRequestVersion) loading.value = false
  }
}

async function linkAccount() {
  if (!/^\d{8}$/.test(linkCode.value) || linking.value) return
  linking.value = true
  error.value = ''
  try {
    await api.post('/api/v1/careerloop/link', { code: linkCode.value })
    linkCode.value = ''
    await loadAnalysis()
  } catch (err: any) {
    error.value = apiMessage(err, '连接失败，请确认连接码仍然有效')
  } finally {
    linking.value = false
  }
}

async function unlinkAccount() {
  if (unlinking.value || loading.value) return
  const confirmed = window.confirm(
    '解除后，网站和高校端将无法继续读取 CareerLoop 成长护照。已下发到小程序的任务不会自动删除。确定解除吗？'
  )
  if (!confirmed) return
  const requestVersion = ++analysisRequestVersion
  unlinking.value = true
  error.value = ''
  try {
    await api.delete('/api/v1/careerloop/link')
    if (requestVersion === analysisRequestVersion) {
      analysis.value = { linked: false }
      loadFailed.value = false
    }
  } catch (err: any) {
    if (requestVersion === analysisRequestVersion) {
      error.value = apiMessage(err, '暂时无法解除连接，请稍后重试')
    }
  } finally {
    if (requestVersion === analysisRequestVersion) unlinking.value = false
  }
}

onMounted(loadAnalysis)
</script>

<style scoped>
.passport-page { max-width: 1280px; margin: 0 auto; }
.passport-hero {
  display: flex; align-items: center; justify-content: space-between; gap: 24px;
  border-top: 3px solid var(--accent-vermilion);
}
.passport-hero h2 { margin: 6px 0 8px; font-family: var(--font-serif); font-size: 26px; }
.passport-hero p { margin: 0; color: var(--text-secondary); }
.eyebrow { font-size: 11px; letter-spacing: .16em; color: var(--accent-vermilion); font-weight: 700; }
.source-badge { border: 1px solid var(--border-color); padding: 9px 12px; font-size: 13px; white-space: nowrap; color: var(--text-tertiary); }
.source-badge.online { color: var(--text-primary); }
.link-layout, .passport-grid { display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(300px, .75fr); gap: 20px; }
.link-card { min-height: 280px; }
.link-copy { line-height: 1.8; margin-bottom: 24px; }
.code-row { display: flex; gap: 12px; align-items: stretch; }
.code-input { font-size: 22px; letter-spacing: .28em; font-variant-numeric: tabular-nums; max-width: 300px; }
.safety-item { display: flex; justify-content: space-between; gap: 20px; padding: 14px 0; border-bottom: 1px solid var(--border-light); font-size: 13px; }
.safety-item:last-child { border-bottom: 0; }
.safety-item span { color: var(--text-tertiary); text-align: right; }
.error-text { color: var(--danger); font-size: 13px; margin: 14px 0 0; }
.source-strip {
  display: flex; align-items: center; gap: 16px; padding: 12px 16px; margin-bottom: 20px;
  background: var(--bg-secondary); border-left: 3px solid var(--accent-sage); font-size: 13px;
}
.source-strip > div:first-child { display: flex; align-items: center; gap: 8px; }
.source-time { margin-left: auto; color: var(--text-tertiary); }
.source-time span { padding: 0 5px; }
.unlink-button { color: var(--danger); border-color: color-mix(in srgb, var(--danger) 42%, var(--border-color)); }
.stat-value.accent { color: var(--accent-vermilion); }
.profile-list { margin: 0; }
.profile-list > div { display: grid; grid-template-columns: 92px 1fr; padding: 11px 0; border-bottom: 1px solid var(--border-light); }
.profile-list dt { color: var(--text-tertiary); font-size: 13px; }
.profile-list dd { margin: 0; font-weight: 600; }
.dimension-list { margin-top: 22px; }
.dimension-row { margin-top: 13px; }
.dimension-row > div:first-child { display: flex; justify-content: space-between; font-size: 13px; margin-bottom: 7px; }
.progress-bar { height: 7px; background: var(--bg-tertiary, #ecebe7); }
.progress-fill { height: 100%; background: linear-gradient(90deg, var(--accent-sage), var(--accent-vermilion)); }
.market-note { color: var(--text-secondary); line-height: 1.75; font-size: 13px; }
.skill-cloud { display: flex; flex-wrap: wrap; gap: 8px; }
.skill-chip { padding: 7px 10px; border: 1px solid var(--accent-sage); font-size: 13px; background: var(--bg-primary); }
.skill-chip.gap { border-color: var(--accent-vermilion); color: var(--accent-vermilion); }
.skill-chip small { color: var(--text-tertiary); margin-left: 3px; }
.method-note { color: var(--text-tertiary); font-size: 11px; margin-top: 18px; padding-top: 12px; border-top: 1px solid var(--border-light); }
.empty-copy { color: var(--text-tertiary); font-size: 13px; line-height: 1.7; }
.task-item { display: flex; gap: 12px; padding: 12px 0; border-bottom: 1px solid var(--border-light); }
.task-item:last-child { border-bottom: 0; }
.task-mark { width: 8px; height: 8px; margin-top: 5px; background: var(--accent-gold); flex: 0 0 auto; }
.task-item strong { font-size: 14px; }
.task-item p { margin: 5px 0 0; color: var(--text-tertiary); font-size: 12px; line-height: 1.6; }
@media (max-width: 900px) {
  .passport-hero, .source-strip { align-items: flex-start; flex-direction: column; }
  .source-time { margin-left: 0; }
  .link-layout, .passport-grid { grid-template-columns: 1fr; }
}
@media (max-width: 600px) {
  .code-row { flex-direction: column; }
  .code-input { max-width: none; }
}
</style>
