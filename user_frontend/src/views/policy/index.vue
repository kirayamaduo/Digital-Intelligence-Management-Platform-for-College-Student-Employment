<template>
  <div>
    <section class="experience-hero">
      <div>
        <div class="hero-kicker">POLICY RAG</div>
        <h2 class="hero-title">问政策时，必须看到依据</h2>
        <p class="hero-copy">
          政策问答基于平台已收录资料检索后生成回答，并展示引用来源。适合查就业补贴、落户、基层项目、社保支持和求职风险。
        </p>
        <div class="prompt-strip">
          <button v-for="s in samples" :key="s" class="prompt-chip" @click="question = s; ask()">{{ s }}</button>
        </div>
      </div>
      <div class="hero-panel">
        <div class="hero-panel-title">提问建议</div>
        <div class="check-list">
          <div class="check-row done"><span class="check-dot">✓</span><span>补充城市、身份和毕业年份</span></div>
          <div class="check-row done"><span class="check-dot">✓</span><span>要求列出申请条件和材料</span></div>
          <div class="check-row done"><span class="check-dot">✓</span><span>查看引用来源再做决策</span></div>
        </div>
      </div>
    </section>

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
        <button v-for="s in samples" :key="s" class="prompt-chip" @click="question = s; ask()">{{ s }}</button>
      </div>
    </div>

    <div v-if="loading" class="card loading-stack">
      <div class="skeleton-line" style="width:42%;"></div>
      <div class="skeleton-card"></div>
      <div class="skeleton-line"></div>
    </div>

    <div v-if="error" class="notice danger">{{ error }}</div>

    <div v-if="answer" class="card">
      <div class="card-header">
        <span class="card-title">回答</span>
        <span class="tag" :class="usedRag ? 'tag-success' : 'tag-warning'">{{ usedRag ? '已检索知识库' : '未命中知识库' }}</span>
      </div>
      <div class="answer-body ai-markdown" v-html="renderAi(answer)"></div>

      <div v-if="sources.length" class="sources">
        <div class="sources-title">引用来源（{{ sources.length }}）</div>
        <div v-for="(s, i) in sources" :key="i" class="source-item">
          <span class="source-idx">{{ i + 1 }}</span>
          <div style="flex:1;min-width:0;">
            <div class="source-title">{{ s.doc_title }}</div>
            <div class="muted" style="font-size:12px;">
              来源：{{ s.source || '平台收录' }} · 相关度 {{ (s.score * 100).toFixed(0) }}%
              <a v-if="s.source_url" :href="s.source_url" target="_blank" rel="noopener" style="margin-left:6px;">{{ hasDeepLink(s.source_url) ? '原文' : '来源站点' }}</a>
            </div>
          </div>
        </div>
      </div>
    </div>
    <div v-else-if="!loading && !error" class="state-panel">
      <div class="state-icon">策</div>
      <div class="state-title">输入一个政策问题</div>
      <div class="state-copy">例如“成都应届生有哪些就业补贴，申请条件是什么？”系统会尽量返回可追溯来源。</div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { renderAiMarkdown } from '../../utils/markdown'
import { streamSse } from '../../utils/stream'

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

function renderAi(text: string) {
  return renderAiMarkdown(text)
}

/** 判断链接是否指向具体文章（有实际路径），而不仅仅是站点根域名。 */
function hasDeepLink(url: string): boolean {
  if (!url) return false
  try {
    const u = new URL(url)
    const path = u.pathname.replace(/\/+$/, '')
    return path.length > 0 || !!u.search
  } catch {
    return false
  }
}

async function ask() {
  if (!question.value.trim() || loading.value) return
  loading.value = true
  error.value = ''
  answer.value = ''
  sources.value = []
  usedRag.value = false
  try {
    await streamSse('/api/v1/knowledge/ask/stream', { question: question.value.trim(), top_k: 4 }, {
      onSources: (data) => {
        sources.value = data?.sources || []
        usedRag.value = !!data?.used_rag
      },
      onDelta: (text) => {
        answer.value += text
      },
      onDone: (data) => {
        // 后端在流结束时会根据最终答案是否「答不出来」纠正命中状态与来源
        if (data && typeof data.used_rag === 'boolean') usedRag.value = data.used_rag
        if (data && Array.isArray(data.sources)) sources.value = data.sources
      },
      onError: (message) => {
        error.value = message || '问答执行失败'
      },
    })
    if (!answer.value.trim() && !error.value) answer.value = '（无回复）'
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
  border-top: 1px dashed var(--border-light);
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
