<template>
  <div class="knowledge-page page-container">
    <h2 class="section-title">知识库管理</h2>
    <p class="muted" style="margin:-6px 0 18px;font-size:13px;">
      将政策资讯切片向量化，构建 RAG 检索库，供用户端「政策问答」与「政策解读专员」检索增强使用。
    </p>

    <div class="stat-grid">
      <div class="card stat-card">
        <div class="stat-value">{{ stats.indexed_documents }}</div>
        <div class="stat-label">已索引文档</div>
        <div class="stat-desc">资讯总数: {{ stats.article_total }}</div>
      </div>
      <div class="card stat-card">
        <div class="stat-value">{{ stats.total_chunks }}</div>
        <div class="stat-label">知识切片数</div>
        <div class="stat-desc">Embedding: {{ stats.embedding_model || 'jieba+hash' }}</div>
      </div>
      <div class="card stat-card" style="display:flex;flex-direction:column;justify-content:center;align-items:flex-start;gap:10px;">
        <div class="stat-label">索引维护</div>
        <button class="btn btn-primary" @click="rebuild" :disabled="rebuilding">
          {{ rebuilding ? '重建中…' : '重建索引' }}
        </button>
        <div class="stat-desc" v-if="rebuildMsg" :style="{ color: rebuildOk ? 'var(--success)' : 'var(--danger)' }">{{ rebuildMsg }}</div>
      </div>
    </div>

    <div class="card">
      <div class="card-header">
        <span class="card-title">RAG 检索探针</span>
        <span class="muted">验证知识库是否能命中真实切片</span>
      </div>
      <div class="probe-row">
        <input v-model="probeQuery" class="form-input" placeholder="输入一个政策、岗位或用户行为问题" @keyup.enter="runProbe" />
        <button class="btn btn-primary" :disabled="probeLoading || !probeQuery.trim()" @click="runProbe">
          {{ probeLoading ? '检索中...' : '检索' }}
        </button>
      </div>
      <table class="data-table" v-if="probeHits.length">
        <thead><tr><th style="width:84px;">分数</th><th style="width:160px;">类型</th><th>命中内容</th></tr></thead>
        <tbody>
          <tr v-for="hit in probeHits" :key="hit.chunk_id">
            <td>{{ hit.score }}</td>
            <td>{{ hit.source_type }} #{{ hit.source_id }}</td>
            <td>
              <strong>{{ hit.title }}</strong>
              <div class="muted hit-content">{{ hit.content }}</div>
            </td>
          </tr>
        </tbody>
      </table>
      <div v-else-if="probeSearched" class="empty-state">没有命中结果</div>
    </div>

    <div class="card">
      <div class="card-header">
        <span class="card-title">知识切片预览</span>
        <span class="tag tag-info">{{ chunks.length }} 条</span>
      </div>
      <table class="data-table" v-if="chunks.length">
        <thead><tr><th style="width:60px;">#</th><th style="width:200px;">来源文档</th><th>切片内容</th></tr></thead>
        <tbody>
          <tr v-for="c in chunks" :key="c.id">
            <td class="muted">{{ c.chunk_index }}</td>
            <td>{{ c.doc_title }}<div class="muted" style="font-size:12px;">{{ c.source }}</div></td>
            <td style="color:var(--text-secondary);font-size:13px;line-height:1.6;">{{ c.content }}</td>
          </tr>
        </tbody>
      </table>
      <div v-else class="empty-state">知识库为空，点击「重建索引」从政策资讯生成知识切片。</div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import api from '../../api'

const stats = ref<any>({ indexed_documents: 0, total_chunks: 0, article_total: 0 })
const chunks = ref<any[]>([])
const rebuilding = ref(false)
const rebuildMsg = ref('')
const rebuildOk = ref(false)
const probeQuery = ref('成都 数据分析 就业见习 补贴')
const probeHits = ref<any[]>([])
const probeLoading = ref(false)
const probeSearched = ref(false)

async function fetchStats() {
  try {
    const res: any = await api.get('/api/v1/knowledge/stats')
    stats.value = res.data || stats.value
  } catch { /* ignore */ }
}

async function fetchChunks() {
  try {
    const res: any = await api.get('/api/v1/knowledge/chunks', { params: { limit: 100 } })
    chunks.value = res.data?.items || []
  } catch { chunks.value = [] }
}

async function rebuild() {
  rebuilding.value = true
  rebuildMsg.value = ''
  try {
    const res: any = await api.post('/api/v1/knowledge/rebuild', {})
    if (res.code !== 200) throw new Error(res.message || '重建失败')
    rebuildOk.value = true
    rebuildMsg.value = `已索引 ${res.data.documents} 篇文档 / ${res.data.chunks} 个切片`
    await fetchStats()
    await fetchChunks()
  } catch (e: any) {
    rebuildOk.value = false
    rebuildMsg.value = e?.message || '重建失败'
  } finally {
    rebuilding.value = false
  }
}

async function runProbe() {
  if (!probeQuery.value.trim()) return
  probeLoading.value = true
  probeSearched.value = true
  try {
    const res: any = await api.post('/api/v1/admin/knowledge/search', {
      query: probeQuery.value,
      top_k: 6,
    })
    probeHits.value = res.data || []
  } catch {
    probeHits.value = []
  } finally {
    probeLoading.value = false
  }
}

onMounted(() => { fetchStats(); fetchChunks(); runProbe() })
</script>

<style scoped>
.probe-row {
  display: flex;
  gap: 10px;
  margin-bottom: 14px;
}

.probe-row .form-input {
  flex: 1;
}

.hit-content {
  margin-top: 4px;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
</style>
