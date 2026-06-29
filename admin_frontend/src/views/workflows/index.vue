<template>
  <div class="workflows-page">
    <div class="toolbar">
      <div>
        <h2>工作流管理</h2>
        <p>统一查看平台工作流、触发入口、运行状态，以及画像处理和知识库向量化闭环。</p>
      </div>
      <div class="toolbar-actions">
        <button class="btn" @click="refreshAll">刷新</button>
        <button class="btn" disabled>创建工作流</button>
        <button class="btn btn-primary" @click="indexPending">索引待处理</button>
        <button class="btn" @click="rebuildKnowledge">重建知识库</button>
      </div>
    </div>

    <div v-if="message" class="notice">{{ message }}</div>

    <div class="workflow-grid">
      <button
        v-for="item in workflowList"
        :key="item.id"
        class="card workflow-card"
        :class="{ active: selectedWorkflow?.id === item.id }"
        @click="selectWorkflow(item)"
      >
        <div class="workflow-top">
          <span class="type-pill">{{ typeText(item.workflow_type) }}</span>
          <span class="workflow-version">{{ item.version || '-' }}</span>
        </div>
        <strong class="workflow-name">{{ item.name }}</strong>
        <p>{{ briefDescription(item.description) }}</p>
        <div class="workflow-meta">
          <span>{{ item.trigger_modes?.length || 0 }} 个触发入口</span>
          <span>{{ item.source || 'builtin' }}</span>
        </div>
        <div class="mermaid-preview" v-html="diagramHtml[item.code] || '<span>图例加载中</span>'"></div>
      </button>
    </div>

    <div v-if="selectedWorkflow" class="card detail-panel">
      <div class="detail-head">
        <div>
          <span class="type-pill">{{ typeText(selectedWorkflow.workflow_type) }}</span>
          <h3>{{ selectedWorkflow.name }}</h3>
          <p>{{ selectedWorkflow.description }}</p>
        </div>
        <div class="detail-meta">
          <span>来源：{{ selectedWorkflow.source || '-' }}</span>
          <span>版本：{{ selectedWorkflow.version || '-' }}</span>
          <span>状态：{{ selectedWorkflow.status || '-' }}</span>
        </div>
      </div>

      <div class="detail-grid">
        <div class="detail-main">
          <div class="card-header">
            <span class="card-title">Mermaid 图例</span>
            <span class="muted">点击卡片后展示完整视图</span>
          </div>
          <div class="mermaid-full" v-html="diagramHtml[selectedWorkflow.code] || ''"></div>
          <details class="mermaid-box">
            <summary>查看 Mermaid 源码</summary>
            <pre>{{ selectedWorkflow.mermaid }}</pre>
          </details>
        </div>

        <div class="detail-side">
          <div class="card-header">
            <span class="card-title">触发入口</span>
            <span class="muted">预留创建/编排接口</span>
          </div>
          <div class="trigger-row">
            <span v-for="mode in selectedWorkflow.trigger_modes || []" :key="mode">{{ triggerText(mode) }}</span>
          </div>

          <div class="node-list">
            <div v-for="node in selectedNodes" :key="node.id">
              <b>{{ node.name }}</b>
              <span>{{ node.type }}</span>
            </div>
          </div>
        </div>
      </div>

      <div v-if="canRunSelectedWorkflow" class="run-card">
        <div class="card-header">
          <span class="card-title">手动试运行</span>
          <span class="muted">集成工作流可从后台直接触发</span>
        </div>
        <textarea
          v-model="runQuery"
          class="form-input"
          rows="4"
          placeholder="例如：我是软件工程应届生，想在成都找 Java 后端，有什么政策和岗位建议？"
        />
        <button class="btn btn-primary" :disabled="running || !runQuery.trim()" @click="runWorkflow">
          {{ running ? '运行中...' : '运行工作流' }}
        </button>
        <div v-if="runResult" class="run-result">
          <strong>结果摘要</strong>
          <p>{{ runResult.natural_language_advice }}</p>
          <div class="result-meta">
            <span>政策 {{ runResult.matched_policies?.length || 0 }}</span>
            <span>岗位 {{ runResult.recommended_jobs?.length || 0 }}</span>
            <span>置信 {{ runResult.confidence || '-' }}</span>
          </div>
        </div>
      </div>
    </div>

    <div class="split-grid">
      <div class="card">
        <div class="card-header">
          <span class="card-title">最近运行记录</span>
          <span class="muted">workflow_runs</span>
        </div>
        <table class="data-table">
          <thead>
            <tr><th>ID</th><th>触发</th><th>状态</th><th>命中</th><th>时间</th></tr>
          </thead>
          <tbody>
            <tr v-for="run in runs" :key="run.id">
              <td>{{ run.id }}</td>
              <td>{{ triggerText(run.trigger_mode) }}</td>
              <td>{{ run.status }}</td>
              <td>{{ run.admin_summary?.rag_hit_count || 0 }} 政策 / {{ run.admin_summary?.job_hit_count || 0 }} 岗位</td>
              <td>{{ formatDate(run.created_at) }}</td>
            </tr>
            <tr v-if="!runs.length">
              <td colspan="5" class="empty-cell">暂无运行记录</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="card">
        <div class="card-header">
          <span class="card-title">闭环健康状态</span>
          <span class="muted">画像 / RAG / 向量库</span>
        </div>
        <div class="health-lines">
          <div><span>画像待处理</span><strong>{{ persona.pending_events ?? 0 }}</strong></div>
          <div><span>知识切片</span><strong>{{ knowledge.total_chunks ?? 0 }}</strong></div>
          <div><span>知识向量</span><strong>{{ knowledge.total_vectors ?? 0 }}</strong></div>
          <div><span>通用向量</span><strong>{{ vectorDb.total_records ?? 0 }}</strong></div>
        </div>
      </div>
    </div>

    <div class="split-grid">
      <div class="card">
        <div class="card-header">
          <span class="card-title">知识库来源分布</span>
          <span class="muted">worker: {{ workers.knowledge_index_loop || '-' }}</span>
        </div>
        <table class="data-table">
          <thead>
            <tr><th>来源类型</th><th>切片数量</th></tr>
          </thead>
          <tbody>
            <tr v-for="(count, type) in knowledge.by_type || {}" :key="type">
              <td>{{ type }}</td>
              <td>{{ count }}</td>
            </tr>
            <tr v-if="!Object.keys(knowledge.by_type || {}).length">
              <td colspan="2" class="empty-cell">暂无知识切片</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="card">
        <div class="card-header">
          <span class="card-title">画像来源事件</span>
          <span class="muted">业务可见来源</span>
        </div>
        <table class="data-table">
          <thead>
            <tr><th>用户</th><th>来源</th><th>内容</th><th>状态</th></tr>
          </thead>
          <tbody>
            <tr v-for="event in (persona.recent_source_events || []).slice(0, 6)" :key="event.id">
              <td>{{ event.nickname || event.username || event.user_id }}</td>
              <td>{{ sourceText(event.source) }}</td>
              <td class="content-cell">{{ event.content }}</td>
              <td>{{ event.processed ? '已入画像' : '待处理' }}</td>
            </tr>
            <tr v-if="!(persona.recent_source_events || []).length">
              <td colspan="4" class="empty-cell">暂无来源事件</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import mermaid from 'mermaid'
import api from '../../api'

mermaid.initialize({
  startOnLoad: false,
  securityLevel: 'loose',
  theme: 'base',
  themeVariables: {
    primaryColor: '#f7f7f4',
    primaryTextColor: '#24303a',
    primaryBorderColor: '#9aa7b3',
    lineColor: '#7f8a94',
    secondaryColor: '#eef3f8',
    tertiaryColor: '#ffffff',
    fontFamily: 'Inter, "Microsoft YaHei", sans-serif',
  },
})

const status = ref<any>({})
const workflowList = ref<any[]>([])
const runs = ref<any[]>([])
const selectedWorkflow = ref<any>(null)
const diagramHtml = ref<Record<string, string>>({})
const runQuery = ref('我是软件工程应届生，想在成都找 Java 后端，有什么政策和岗位建议？')
const runResult = ref<any>(null)
const running = ref(false)
const message = ref('')
let renderSeq = 0

const persona = computed(() => status.value.persona || {})
const knowledge = computed(() => status.value.knowledge || {})
const vectorDb = computed(() => status.value.vector_db || {})
const workers = computed(() => status.value.workers || {})
const selectedNodes = computed(() => selectedWorkflow.value?.definition?.nodes || [])
const canRunSelectedWorkflow = computed(() => selectedWorkflow.value?.code === 'policy_job_recommend_coze_v1')

async function fetchStatus() {
  try {
    const res: any = await api.get('/api/v1/admin/workflows/status')
    status.value = res.data || {}
  } catch {
    const stats: any = await api.get('/api/v1/knowledge/stats')
    status.value = {
      ...status.value,
      knowledge: {
        ...(status.value.knowledge || {}),
        ...(stats.data || {}),
      },
      persona: status.value.persona || {},
      vector_db: status.value.vector_db || {},
      workers: status.value.workers || {},
    }
    throw new Error('workflow status fallback used')
  }
}

async function fetchWorkflows() {
  const res: any = await api.get('/api/v1/workflows')
  workflowList.value = res.data || []
  if (!selectedWorkflow.value && workflowList.value.length) selectedWorkflow.value = workflowList.value[0]
  await renderWorkflowDiagrams()
}

async function fetchRuns() {
  const res: any = await api.get('/api/v1/workflows/runs')
  runs.value = res.data || []
}

async function refreshAll() {
  message.value = ''
  const results = await Promise.allSettled([fetchStatus(), fetchWorkflows(), fetchRuns()])
  if (results.some(item => item.status === 'rejected')) message.value = '部分数据加载失败'
}

async function renderWorkflowDiagrams() {
  await nextTick()
  const rendered: Record<string, string> = {}
  for (const item of workflowList.value) {
    if (!item.code || !item.mermaid) continue
    try {
      const id = `workflow_${item.code.replace(/[^a-zA-Z0-9_]/g, '_')}_${renderSeq++}`
      const { svg } = await mermaid.render(id, item.mermaid)
      rendered[item.code] = svg
    } catch {
      rendered[item.code] = `<pre>${escapeHtml(item.mermaid)}</pre>`
    }
  }
  diagramHtml.value = rendered
}

function selectWorkflow(item: any) {
  selectedWorkflow.value = item
  runResult.value = null
}

async function runWorkflow() {
  if (!selectedWorkflow.value || !runQuery.value.trim()) return
  running.value = true
  runResult.value = null
  try {
    const res: any = await api.post(`/api/v1/workflows/${selectedWorkflow.value.code}/run`, {
      query: runQuery.value,
      trigger_mode: 'admin_manual'
    })
    runResult.value = res.data || {}
    await fetchRuns()
  } catch {
    message.value = '工作流运行失败'
  } finally {
    running.value = false
  }
}

async function indexPending() {
  try {
    const res: any = await api.post('/api/v1/admin/knowledge/index-pending')
    message.value = `索引完成：${JSON.stringify(res.data || {})}`
    await fetchStatus()
  } catch {
    message.value = '待处理索引失败'
  }
}

async function rebuildKnowledge() {
  try {
    const res: any = await api.post('/api/v1/admin/knowledge/rebuild')
    message.value = `知识库重建完成：${JSON.stringify(res.data || {})}`
    await fetchStatus()
  } catch {
    message.value = '知识库重建失败'
  }
}

function typeText(type: string) {
  const map: Record<string, string> = {
    integration: '集成工作流',
    persona: '画像工作流',
    rag: 'RAG 工作流',
    system: '系统工作流'
  }
  return map[type] || type || '-'
}

function triggerText(mode: string) {
  const map: Record<string, string> = {
    chat_mention: '群聊 @',
    agent_panel: '数字员工',
    admin_manual: '管理员',
    batch: '批处理',
    event_sink: '事件沉淀'
  }
  return map[mode] || mode || '-'
}

function sourceText(source: string) {
  const map: Record<string, string> = {
    chat: '群聊',
    query: '智能问数',
    workflow: '工作流',
    massive_vector_seed_v1: '行为'
  }
  return map[source] || source || '-'
}

function briefDescription(value: string) {
  if (!value) return '暂无描述'
  return value.length > 52 ? `${value.slice(0, 52)}...` : value
}

function escapeHtml(value: string) {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;')
}

function formatDate(value: string) {
  return value ? value.slice(0, 16).replace('T', ' ') : '-'
}

onMounted(refreshAll)
</script>

<style scoped>
.toolbar {
  display: flex;
  justify-content: space-between;
  gap: 24px;
  align-items: flex-start;
  margin-bottom: 20px;
}

.toolbar h2 {
  margin: 0 0 4px;
  font-size: 20px;
}

.toolbar p,
.muted {
  color: var(--text-tertiary);
  font-size: 13px;
  margin: 0;
}

.toolbar-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.notice {
  margin-bottom: 16px;
  padding: 10px 12px;
  border: 1px solid var(--border-color);
  color: var(--text-secondary);
  background: var(--bg-secondary);
}

.workflow-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(330px, 1fr));
  gap: 16px;
  margin-bottom: 18px;
}

.workflow-card {
  text-align: left;
  cursor: pointer;
  border-radius: 6px;
  background: var(--bg-primary);
  color: inherit;
  min-height: 300px;
}

.workflow-card.active {
  border-color: var(--primary);
  box-shadow: 0 8px 26px rgba(68, 93, 123, 0.12);
}

.workflow-top,
.workflow-meta,
.detail-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: flex-start;
}

.workflow-name {
  display: block;
  margin-top: 12px;
  font-size: 17px;
}

.workflow-card p {
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.7;
  min-height: 44px;
  margin: 8px 0 10px;
}

.workflow-version,
.workflow-meta {
  color: var(--text-tertiary);
  font-size: 12px;
}

.type-pill,
.trigger-row span {
  border: 1px solid var(--border-color);
  padding: 3px 8px;
  font-size: 12px;
  color: var(--text-secondary);
  white-space: nowrap;
}

.trigger-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 10px 0 16px;
}

.mermaid-preview {
  height: 132px;
  margin-top: 14px;
  padding: 8px;
  border: 1px solid var(--border-light);
  background: var(--bg-secondary);
  overflow: hidden;
}

.mermaid-preview :deep(svg),
.mermaid-full :deep(svg) {
  width: 100%;
  height: 100%;
  max-width: none;
}

.detail-panel {
  margin-bottom: 16px;
}

.detail-head {
  align-items: flex-start;
  border-bottom: 1px solid var(--border-light);
  padding-bottom: 16px;
  margin-bottom: 16px;
}

.detail-head h3 {
  margin: 8px 0 6px;
  font-size: 20px;
}

.detail-head p {
  margin: 0;
  color: var(--text-secondary);
  line-height: 1.8;
}

.detail-meta {
  display: grid;
  gap: 8px;
  min-width: 180px;
  color: var(--text-tertiary);
  font-size: 13px;
  text-align: right;
}

.detail-grid,
.split-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(320px, 0.65fr);
  gap: 16px;
  margin-bottom: 16px;
}

.detail-main,
.detail-side,
.run-card {
  border: 1px solid var(--border-light);
  padding: 16px;
  background: var(--bg-primary);
}

.mermaid-full {
  height: 320px;
  padding: 12px;
  background: var(--bg-secondary);
  border: 1px solid var(--border-light);
  overflow: auto;
}

.mermaid-box {
  margin-top: 12px;
  font-size: 13px;
}

.mermaid-box pre {
  white-space: pre-wrap;
  background: var(--bg-secondary);
  padding: 12px;
  overflow: auto;
}

.node-list {
  display: grid;
  gap: 8px;
}

.node-list div {
  border: 1px solid var(--border-light);
  background: var(--bg-secondary);
  padding: 10px 12px;
}

.node-list b,
.node-list span {
  display: block;
}

.node-list span {
  color: var(--text-tertiary);
  font-size: 12px;
  margin-top: 3px;
}

.run-card textarea {
  resize: vertical;
  margin-bottom: 10px;
}

.run-result {
  margin-top: 14px;
  border-top: 1px solid var(--border-light);
  padding-top: 12px;
}

.run-result p {
  color: var(--text-secondary);
  line-height: 1.8;
  white-space: pre-wrap;
}

.result-meta,
.health-lines {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.result-meta span,
.health-lines div {
  border: 1px solid var(--border-light);
  padding: 10px;
  background: var(--bg-secondary);
}

.health-lines {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.health-lines span,
.health-lines strong {
  display: block;
}

.health-lines span {
  color: var(--text-tertiary);
  font-size: 13px;
  margin-bottom: 4px;
}

.content-cell {
  max-width: 420px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

@media (max-width: 1100px) {
  .toolbar,
  .detail-grid,
  .split-grid,
  .detail-head {
    grid-template-columns: 1fr;
    display: grid;
  }

  .toolbar {
    display: block;
  }

  .detail-meta {
    text-align: left;
  }
}
</style>
