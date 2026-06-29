<template>
  <div class="workflows-page">
    <div class="toolbar">
      <div>
        <h2>任务闭环状态</h2>
        <p>用户画像处理与知识库向量化的运行态监控。</p>
      </div>
      <div class="toolbar-actions">
        <button class="btn" @click="fetchStatus">刷新</button>
        <button class="btn btn-primary" @click="indexPending">索引待处理</button>
        <button class="btn" @click="rebuildKnowledge">重建知识库</button>
      </div>
    </div>

    <div class="metric-grid">
      <div class="metric-item">
        <span class="metric-label">事件总量</span>
        <strong>{{ persona.total_events ?? 0 }}</strong>
      </div>
      <div class="metric-item">
        <span class="metric-label">待画像处理</span>
        <strong>{{ persona.pending_events ?? 0 }}</strong>
      </div>
      <div class="metric-item">
        <span class="metric-label">已处理事件</span>
        <strong>{{ persona.processed_events ?? 0 }}</strong>
      </div>
      <div class="metric-item">
        <span class="metric-label">处理失败</span>
        <strong>{{ persona.failed_events ?? 0 }}</strong>
      </div>
      <div class="metric-item">
        <span class="metric-label">知识切块</span>
        <strong>{{ knowledge.total_chunks ?? 0 }}</strong>
      </div>
      <div class="metric-item">
        <span class="metric-label">向量数量</span>
        <strong>{{ knowledge.total_vectors ?? 0 }}</strong>
      </div>
      <div class="metric-item">
        <span class="metric-label">通用向量</span>
        <strong>{{ vectorDb.total_records ?? 0 }}</strong>
      </div>
      <div class="metric-item">
        <span class="metric-label">待向量化</span>
        <strong>{{ knowledge.pending_vectors ?? 0 }}</strong>
      </div>
      <div class="metric-item">
        <span class="metric-label">最近索引</span>
        <strong>{{ knowledge.latest_chunk?.source_type || '-' }}</strong>
      </div>
    </div>

    <div v-if="message" class="notice">{{ message }}</div>

    <div class="health-grid">
      <div class="card health-card">
        <div class="card-header">
          <span class="card-title">向量数据库</span>
          <span class="health-badge" :class="healthClass(vectorDb.health)">{{ healthText(vectorDb.health) }}</span>
        </div>
        <div class="health-line">
          <span>记录总量</span>
          <strong>{{ vectorDb.total_records ?? 0 }}</strong>
        </div>
        <div class="health-line">
          <span>空向量</span>
          <strong>{{ vectorDb.empty_records ?? 0 }}</strong>
        </div>
        <div class="health-line">
          <span>默认维度</span>
          <strong>{{ vectorDb.expected_hash_dim ?? '-' }}</strong>
        </div>
        <div class="probe-box">
          <span>检索探针</span>
          <b>{{ probeText(vectorDb.probe_status, vectorDb.probe_hits) }}</b>
        </div>
      </div>

      <div class="card health-card">
        <div class="card-header">
          <span class="card-title">知识库向量</span>
          <span class="health-badge" :class="healthClass(knowledge.health)">{{ healthText(knowledge.health) }}</span>
        </div>
        <div class="coverage-row">
          <span>切块覆盖率</span>
          <strong>{{ knowledge.coverage_percent ?? 0 }}%</strong>
        </div>
        <div class="coverage-track">
          <i :style="{ width: `${Math.min(Number(knowledge.coverage_percent || 0), 100)}%` }"></i>
        </div>
        <div class="health-line">
          <span>知识切块 / 向量</span>
          <strong>{{ knowledge.total_chunks ?? 0 }} / {{ knowledge.total_vectors ?? 0 }}</strong>
        </div>
        <div class="probe-box">
          <span>检索探针</span>
          <b>{{ probeText(knowledge.probe_status, knowledge.probe_hits) }}</b>
        </div>
      </div>
    </div>

    <div class="split-grid">
      <div class="card">
        <div class="card-header">
          <span class="card-title">画像事件分布</span>
          <span class="muted">worker: {{ workers.persona_loop || '-' }}</span>
        </div>
        <table class="data-table">
          <thead>
            <tr><th>事件类型</th><th>数量</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in persona.event_types || []" :key="item.event_type">
              <td>{{ item.event_type }}</td>
              <td>{{ item.count }}</td>
            </tr>
            <tr v-if="!(persona.event_types || []).length">
              <td colspan="2" class="empty-cell">暂无事件</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="card">
        <div class="card-header">
          <span class="card-title">通用向量分布</span>
          <span class="muted">vector_records</span>
        </div>
        <table class="data-table">
          <thead>
            <tr><th>引用类型</th><th>向量数量</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in vectorDb.by_ref_type || []" :key="item.ref_type">
              <td>{{ item.ref_type }}</td>
              <td>{{ item.count }}</td>
            </tr>
            <tr v-if="!(vectorDb.by_ref_type || []).length">
              <td colspan="2" class="empty-cell">暂无通用向量</td>
            </tr>
          </tbody>
        </table>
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
            <tr><th>来源类型</th><th>切块数量</th></tr>
          </thead>
          <tbody>
            <tr v-for="(count, type) in knowledge.by_type || {}" :key="type">
              <td>{{ type }}</td>
              <td>{{ count }}</td>
            </tr>
            <tr v-if="!Object.keys(knowledge.by_type || {}).length">
              <td colspan="2" class="empty-cell">暂无知识切块</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="card">
        <div class="card-header">
          <span class="card-title">向量维度分布</span>
          <span class="muted">用于发现异常维度</span>
        </div>
        <table class="data-table">
          <thead>
            <tr><th>维度</th><th>数量</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in vectorDb.dim_distribution || []" :key="item.dim">
              <td>{{ item.dim }}</td>
              <td>{{ item.count }}</td>
            </tr>
            <tr v-if="!(vectorDb.dim_distribution || []).length">
              <td colspan="2" class="empty-cell">暂无维度统计</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="card">
      <div class="card-header">
        <span class="card-title">画像来源事件</span>
        <span class="muted">业务可见的聊天、问数和行为记录</span>
      </div>
      <table class="data-table source-table">
        <thead>
          <tr><th>用户</th><th>类型</th><th>来源</th><th>业务位置</th><th>内容</th><th>状态</th><th>时间</th></tr>
        </thead>
        <tbody>
          <tr v-for="event in persona.recent_source_events || []" :key="event.id">
            <td>{{ event.nickname || event.username || event.user_id }}</td>
            <td>{{ eventTypeText(event.event_type) }}</td>
            <td><span class="source-pill">{{ sourceText(event.source) }}</span></td>
            <td>{{ businessPlace(event) }}</td>
            <td class="content-cell">{{ event.content }}</td>
            <td>{{ event.processed ? '已入画像' : '待处理' }}</td>
            <td>{{ formatDate(event.created_at) }}</td>
          </tr>
          <tr v-if="!(persona.recent_source_events || []).length">
            <td colspan="7" class="empty-cell">暂无画像来源事件</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="card">
      <div class="card-header">
        <span class="card-title">画像处理错误</span>
      </div>
      <table class="data-table">
        <thead>
          <tr><th>ID</th><th>用户</th><th>事件</th><th>来源</th><th>错误</th><th>时间</th></tr>
        </thead>
        <tbody>
          <tr v-for="event in persona.recent_errors || []" :key="event.id">
            <td>{{ event.id }}</td>
            <td>{{ event.user_id }}</td>
            <td>{{ event.event_type }}</td>
            <td>{{ event.source }}</td>
            <td class="error-text">{{ event.error }}</td>
            <td>{{ formatDate(event.created_at) }}</td>
          </tr>
          <tr v-if="!(persona.recent_errors || []).length">
            <td colspan="6" class="empty-cell">暂无错误</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import api from '../../api'

const status = ref<any>({})
const message = ref('')

const persona = computed(() => status.value.persona || {})
const knowledge = computed(() => status.value.knowledge || {})
const vectorDb = computed(() => status.value.vector_db || {})
const workers = computed(() => status.value.workers || {})

async function fetchStatus() {
  try {
    const res: any = await api.get('/api/v1/admin/workflows/status')
    status.value = res.data || {}
  } catch {
    message.value = '状态加载失败'
  }
}

async function indexPending() {
  try {
    const res: any = await api.post('/api/v1/admin/knowledge/index-pending')
    message.value = `待处理索引完成：${JSON.stringify(res.data || {})}`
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

function formatDate(value: string) {
  return value ? value.slice(0, 16).replace('T', ' ') : '-'
}

function healthText(value: string) {
  if (value === 'healthy') return '正常'
  if (value === 'warning') return '需关注'
  return '暂无数据'
}

function healthClass(value: string) {
  if (value === 'healthy') return 'healthy'
  if (value === 'warning') return 'warning'
  return 'empty'
}

function probeText(status: string, hits: any[]) {
  if (status === 'skipped_large') return '数据量大，已跳过'
  if (status === 'error') return '探针异常'
  return (hits || []).length ? '可命中' : '暂无命中'
}

function eventTypeText(type: string) {
  const map: Record<string, string> = {
    chat_message: '聊天',
    data_query: '问数',
    search_query: '搜索',
    job_view: '浏览岗位',
    job_apply_click: '投递意向',
    article_view: '阅读'
  }
  return map[type] || type || '-'
}

function sourceText(source: string) {
  const map: Record<string, string> = {
    chat: '群聊',
    query: '智能问数',
    massive_vector_seed_v1: '行为'
  }
  return map[source] || source || '-'
}

function businessPlace(event: any) {
  if (event.room_name) return event.room_name
  if (event.visible_in === 'query_logs') return '智能问数日志'
  if (event.visible_in === 'activity') return '用户行为轨迹'
  return event.title || '-'
}

onMounted(fetchStatus)
</script>

<style scoped>
.toolbar {
  display: flex;
  justify-content: space-between;
  gap: 24px;
  align-items: flex-start;
  margin-bottom: 24px;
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

.metric-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 24px;
}

.metric-item {
  border: 1px solid var(--border-color);
  padding: 18px 20px;
  background: var(--bg-primary);
  min-height: 96px;
}

.metric-label {
  display: block;
  color: var(--text-tertiary);
  font-size: 13px;
  margin-bottom: 10px;
}

.metric-item strong {
  font-size: 26px;
  line-height: 1.2;
  font-family: var(--font-sans);
}

.notice {
  border: 1px solid var(--accent-sage);
  color: var(--accent-sage);
  padding: 10px 14px;
  margin-bottom: 20px;
  font-size: 13px;
}

.health-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px;
  margin-bottom: 24px;
}

.health-card {
  margin-bottom: 0;
}

.health-badge {
  border: 1px solid var(--border-color);
  padding: 3px 10px;
  font-size: 12px;
}

.health-badge.healthy {
  border-color: var(--success);
  color: var(--success);
}

.health-badge.warning {
  border-color: var(--warning);
  color: var(--warning);
}

.health-badge.empty {
  color: var(--text-tertiary);
}

.health-line,
.coverage-row,
.probe-box {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  font-size: 14px;
  padding: 8px 0;
  border-bottom: 1px solid var(--border-light);
}

.health-line span,
.coverage-row span,
.probe-box span {
  color: var(--text-tertiary);
}

.coverage-track {
  height: 8px;
  border: 1px solid var(--border-light);
  margin: 6px 0 12px;
}

.coverage-track i {
  display: block;
  height: 100%;
  background: var(--accent-sage);
}

.split-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px;
}

.empty-cell {
  text-align: center;
  padding: 32px;
  color: var(--text-tertiary);
}

.error-text {
  max-width: 420px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--danger);
}

.source-table {
  table-layout: fixed;
}

.source-table th:nth-child(1),
.source-table td:nth-child(1) {
  width: 150px;
}

.source-table th:nth-child(5),
.source-table td:nth-child(5) {
  width: 34%;
}

.content-cell {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.source-pill {
  display: inline-flex;
  align-items: center;
  border: 1px solid var(--border-color);
  padding: 2px 8px;
  font-size: 12px;
  white-space: nowrap;
}

@media (max-width: 1080px) {
  .metric-grid,
  .health-grid,
  .split-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
