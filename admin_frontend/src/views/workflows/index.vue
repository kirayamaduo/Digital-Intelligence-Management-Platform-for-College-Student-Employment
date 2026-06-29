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
        <span class="metric-label">待向量化</span>
        <strong>{{ knowledge.pending_vectors ?? 0 }}</strong>
      </div>
      <div class="metric-item">
        <span class="metric-label">最近索引</span>
        <strong>{{ knowledge.latest_chunk?.source_type || '-' }}</strong>
      </div>
    </div>

    <div v-if="message" class="notice">{{ message }}</div>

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
  grid-template-columns: repeat(4, minmax(0, 1fr));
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

@media (max-width: 1080px) {
  .metric-grid,
  .split-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
