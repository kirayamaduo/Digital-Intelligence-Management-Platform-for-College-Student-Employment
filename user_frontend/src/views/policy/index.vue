<template>
  <div>
    <div class="card">
      <div class="card-header">
        <span class="card-title">政策问答</span>
        <span class="tag tag-info">RAG 检索增强 · 答案附引用来源</span>
      </div>
      <p class="muted" style="margin-bottom:12px;font-size:13px;">
        基于平台收录的就业政策资讯做检索增强问答，答案依据真实资料生成，并在下方标注引用来源，避免凭空编造。
      </p>
      <div class="row" style="flex-wrap:nowrap;">
        <input v-model="question" class="form-input" style="flex:1;" placeholder="例如：应届生在成都落户有什么政策？" @keyup.enter="ask" />
        <button class="btn btn-primary" @click="ask" :disabled="loading">{{ loading ? '检索中…' : '提问' }}</button>
      </div>
      <div class="row" style="margin-top:14px;gap:8px;flex-wrap:wrap;">
        <span class="toolbar-hint">试试：</span>
        <span v-for="s in samples" :key="s" class="tag" style="cursor:pointer;" @click="question = s; ask()">{{ s }}</span>
      </div>
    </div>

    <div v-if="error" class="card"><div class="empty-state" style="color:var(--danger);">{{ error }}</div></div>

    <div v-if="answer" class="card">
      <div class="card-header">
        <span class="card-title">回答</span>
        <span class="tag" :class="usedRag ? 'tag-success' : 'tag-warning'">{{ usedRag ? '已检索知识库' : '未命中知识库' }}</span>
      </div>
      <div class="answer-body">{{ answer }}</div>

      <div v-if="sources.length" class="sources">
        <div class="sources-title">引用来源（{{ sources.length }}）</div>
        <div v-for="(s, i) in sources" :key="i" class="source-item">
          <span class="source-idx">{{ i + 1 }}</span>
          <div style="flex:1;min-width:0;">
            <div class="source-title">{{ s.doc_title }}</div>
            <div class="muted" style="font-size:12px;">
              来源：{{ s.source || '平台收录' }} · 相关度 {{ (s.score * 100).toFixed(0) }}%
              <a v-if="s.source_url" :href="s.source_url" target="_blank" rel="noopener" style="margin-left:6px;">原文</a>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import api from '../../api'

const samples = [
  '应届生落户有哪些政策？',
  '基层就业项目有哪些？',
  '灵活就业有什么社保支持？',
  '如何防范求职诈骗？',
]

const question = ref('')
const loading = ref(false)
const error = ref('')
const answer = ref('')
const sources = ref<any[]>([])
const usedRag = ref(false)

async function ask() {
  if (!question.value.trim() || loading.value) return
  loading.value = true
  error.value = ''
  try {
    const res: any = await api.post('/api/v1/knowledge/ask', { question: question.value.trim() })
    if (res.code !== 200) throw new Error(res.message || '问答失败')
    answer.value = res.data.answer || ''
    sources.value = res.data.sources || []
    usedRag.value = !!res.data.used_rag
  } catch (e: any) {
    answer.value = ''
    sources.value = []
    error.value = e?.message || '问答执行失败'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.answer-body {
  white-space: pre-wrap;
  line-height: 1.7;
  color: var(--text-primary);
}
.sources {
  margin-top: 18px;
  padding-top: 14px;
  border-top: 1px dashed var(--border);
}
.sources-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-secondary);
  margin-bottom: 10px;
}
.source-item {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  padding: 8px 0;
}
.source-idx {
  flex: 0 0 22px;
  height: 22px;
  border-radius: 50%;
  background: var(--bg-tertiary, #eef);
  color: var(--text-secondary);
  font-size: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.source-title {
  font-size: 14px;
  color: var(--text-primary);
  font-weight: 500;
}
</style>
