<template>
  <div class="workflows-page">
    <div class="toolbar">
      <div>
        <h2>工作流管理</h2>
        <p>查看平台工作流定义、触发方式、运行记录，以及画像处理和知识库向量化状态。</p>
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
      <div
        v-for="item in workflowList"
        :key="item.id"
        class="card workflow-card"
        :class="{ active: selectedWorkflow?.id === item.id }"
        @click="selectWorkflow(item)"
      >
        <div class="workflow-top">
          <strong>{{ item.name }}</strong>
          <span class="type-pill">{{ typeText(item.workflow_type) }}</span>
        </div>
        <p>{{ item.description }}</p>
        <div class="trigger-row">
          <span v-for="mode in item.trigger_modes || []" :key="mode">{{ triggerText(mode) }}</span>
        </div>
      </div>
    </div>

    <div v-if="selectedWorkflow" class="detail-grid">
      <div class="card">
        <div class="card-header">
          <span class="card-title">工作流图例</span>
          <span class="muted">{{ selectedWorkflow.source }} · {{ selectedWorkflow.version }}</span>
        </div>
        <div class="flow-legend">
          <template v-for="(node, index) in selectedNodes" :key="node.id">
            <div class="flow-node">
              <b>{{ node.name }}</b>
              <span>{{ node.type }}</span>
            </div>
            <div v-if="index < selectedNodes.length - 1" class="flow-arrow">→</div>
          </template>
        </div>
        <details class="mermaid-box">
          <summary>查看 Mermaid 源码</summary>
          <pre>{{ selectedWorkflow.mermaid }}</pre>
        </details>
      </div>

      <div class="card run-card">
        <div class="card-header">
          <span class="card-title">手动试运行</span>
          <span class="muted">当前登录用户画像</span>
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
import { computed, onMounted, ref } from 'vue'
import api from '../../api'

const status = ref<any>({})
const workflowList = ref<any[]>([])
const runs = ref<any[]>([])
const selectedWorkflow = ref<any>(null)
const runQuery = ref('我是软件工程应届生，想在成都找 Java 后端，有什么政策和岗位建议？')
const runResult = ref<any>(null)
const running = ref(false)
const message = ref('')

const persona = computed(() => status.value.persona || {})
const knowledge = computed(() => status.value.knowledge || {})
const vectorDb = computed(() => status.value.vector_db || {})
const workers = computed(() => status.value.workers || {})
const selectedNodes = computed(() => selectedWorkflow.value?.definition?.nodes || [])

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
    batch: '批处理'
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
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 14px;
  margin-bottom: 18px;
}

.workflow-card {
  cursor: pointer;
  border-radius: 6px;
}

.workflow-card.active {
  border-color: var(--primary);
}

.workflow-top {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: center;
  margin-bottom: 8px;
}

.workflow-card p {
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.7;
  min-height: 44px;
  margin: 0 0 12px;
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
}

.detail-grid,
.split-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.3fr) minmax(340px, 0.7fr);
  gap: 16px;
  margin-bottom: 16px;
}

.flow-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  padding: 10px 0 4px;
}

.flow-node {
  min-width: 130px;
  border: 1px solid var(--border-color);
  padding: 10px 12px;
  background: var(--bg-secondary);
}

.flow-node b,
.flow-node span {
  display: block;
}

.flow-node span {
  margin-top: 3px;
  color: var(--text-tertiary);
  font-size: 12px;
}

.flow-arrow {
  color: var(--text-tertiary);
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
  .split-grid {
    grid-template-columns: 1fr;
    display: grid;
  }

  .toolbar {
    display: block;
  }
}
</style>
