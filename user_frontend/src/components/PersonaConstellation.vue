<template>
  <div class="persona-panel">
    <div v-if="!loaded" class="state-box muted">画像加载中…</div>
    <template v-else>
      <!-- 一句话画像摘要：说清「你是谁、画像有什么用」 -->
      <div class="summary-card card">
        <p class="summary-text">{{ portraitSummary }}</p>
        <div class="summary-actions row" style="gap:8px;flex-wrap:wrap;margin-top:14px;">
          <router-link to="/recommend" class="action-link">智能推荐</router-link>
          <router-link to="/query" class="action-link">就业问数</router-link>
          <button type="button" class="action-link btn-link" @click="$emit('go-ask')">画像分析员</button>
        </div>
      </div>

      <!-- 就业指数 + 所属人群（借鉴 Unomi 的 scores / segments） -->
      <div v-if="scores.length || segments.length" class="card insight-card">
        <div v-if="scores.length" class="scores-row">
          <div v-for="sc in scores" :key="sc.key" class="score-item" :title="sc.hint">
            <div class="score-ring" :style="scoreRingStyle(sc.value)"><span>{{ sc.value }}</span></div>
            <div class="score-meta">
              <div class="score-label">{{ sc.label }}</div>
              <div class="score-hint muted">{{ sc.hint }}</div>
            </div>
          </div>
        </div>

        <template v-if="segments.length">
          <hr v-if="scores.length" class="divider" />
          <div class="seg-head">
            <span class="seg-title">你当前属于的人群</span>
            <span class="muted" style="font-size:12px;">{{ segments.length }} 个 · 随资料与行为动态变化</span>
          </div>
          <div class="seg-list">
            <span
              v-for="s in segments"
              :key="s.id"
              class="seg-chip"
              :class="'seg-' + s.kind"
              :title="s.description + (s.reason ? '（依据：' + s.reason + '）' : '')"
            >
              <span class="seg-label">{{ s.label }}</span>
              <span v-if="s.reason" class="seg-reason">{{ s.reason }}</span>
            </span>
          </div>
          <p class="seg-foot muted">人群用于「同路人」撮合与岗位/群组推荐，帮你找到方向相近的同学。</p>
        </template>
      </div>

      <div class="grid-2 persona-main">
        <!-- 左：用户自贴标签（核心交互） -->
        <div class="card tag-card">
          <div class="card-header">
            <span class="card-title">我的标签</span>
            <span class="muted" style="font-size:12px;">{{ localTags.length }}/30</span>
          </div>
          <p class="card-desc muted">自己贴的标签会<strong>直接参与</strong>岗位推荐、问数过滤和好友撮合。每人标签数量、内容都可以不同。</p>

          <div class="chip-input" @click="tagInputEl?.focus()">
            <span v-for="(t, i) in localTags" :key="t + i" class="chip chip-manual">
              {{ t }}
              <button type="button" class="chip-x" aria-label="移除" @click.stop="removeTag(i)">×</button>
            </span>
            <input
              ref="tagInputEl"
              v-model="tagDraft"
              class="chip-field"
              :placeholder="localTags.length ? '继续添加…' : '输入标签后回车，如 Vue、成都、慢热'"
              maxlength="30"
              @compositionstart="isComposing = true"
              @compositionend="isComposing = false"
              @keydown.enter.prevent="commitTag"
              @keydown="onTagKeydown"
              @blur="commitTag"
            />
          </div>
          <p class="hint muted">回车或逗号添加；最多 30 个，每个不超过 30 字。</p>

          <div v-if="suggestedTags.length" class="suggest-block">
            <span class="suggest-label muted">系统建议（来自你的资料与行为，点一下即可添加）：</span>
            <div class="suggest-row">
              <button
                v-for="s in suggestedTags"
                :key="s"
                type="button"
                class="suggest-btn"
                @click="addSuggested(s)"
              >+ {{ s }}</button>
            </div>
          </div>

          <div class="row" style="justify-content:flex-end;align-items:center;gap:10px;margin-top:14px;">
            <span v-if="tagSaved" class="ok-msg">已保存</span>
            <span v-if="tagErr" class="err-msg">{{ tagErr }}</span>
            <button type="button" class="btn btn-primary btn-sm" :disabled="tagSaving || !tagsDirty" @click="saveTags">
              {{ tagSaving ? '保存中…' : '保存标签' }}
            </button>
          </div>
        </div>

        <!-- 右：系统识别的特质（只读、按类别，无空槽） -->
        <div class="card">
          <div class="card-header">
            <span class="card-title">系统读懂的你</span>
            <span class="muted" style="font-size:12px;">{{ systemTraits.length }} 项</span>
          </div>
          <p class="card-desc muted">来自问数、简历、讨论、浏览等行为自动识别；每人识别到的类别和数量都不同。</p>

          <template v-if="systemGroups.length">
            <div v-for="g in systemGroups" :key="g.key" class="sys-group">
              <div class="sys-group-head">
                <span class="sys-dot" :style="{ background: g.color }"></span>
                <span class="sys-group-title">{{ g.label }}</span>
                <span class="muted" style="font-size:12px;margin-left:auto;">{{ g.count }}</span>
              </div>
              <ul class="sys-list">
                <li v-for="t in g.traits" :key="t.id" class="sys-item">
                  <span class="sys-value">{{ t.value }}</span>
                  <span v-if="t.label !== t.value" class="sys-label muted">{{ t.label }}</span>
                  <span class="sys-src tag tag-info">{{ sourceLabel(t.source) }}</span>
                </li>
              </ul>
            </div>
          </template>
          <div v-else class="sys-empty muted">
            <p>暂无系统识别特质。去试试<strong>就业问数</strong>、<strong>改简历</strong>或<strong>讨论交流</strong>，画像会自动生长。</p>
            <div class="row" style="gap:8px;margin-top:12px;">
              <button type="button" class="btn btn-sm" @click="$emit('go-basic')">补充基本资料</button>
              <button type="button" class="btn btn-sm btn-primary" @click="$emit('go-home')">浏览岗位</button>
            </div>
          </div>
        </div>
      </div>

      <!-- 画像生长记录（折叠，不抢主视觉） -->
      <details class="growth card">
        <summary class="growth-summary">
          <span>画像是怎么长出来的</span>
          <span class="muted">{{ eventTotal }} 条行为信号 · {{ updatedLabel }}</span>
        </summary>
        <div class="growth-body">
          <div v-if="sources.length" class="row" style="gap:6px;flex-wrap:wrap;margin-bottom:12px;">
            <span v-for="s in sources" :key="s" class="tag tag-info">{{ sourceLabel(s) }}</span>
          </div>
          <div v-if="recentEvents.length" class="event-list">
            <div v-for="e in recentEvents" :key="e.id" class="event-row">
              <span class="event-type" :class="e.processed ? 'done' : 'pending'">{{ eventTypeLabel(e.event_type) }}</span>
              <span class="event-content">{{ e.content || '（无摘要）' }}</span>
              <span class="event-time muted">{{ formatTime(e.created_at) }}</span>
            </div>
          </div>
          <p v-else class="muted">暂无行为记录，使用平台后这里会显示画像依据。</p>
        </div>
      </details>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { authApi } from '../api/auth'

const props = defineProps<{
  persona: Record<string, any>
  loaded: boolean
}>()

const emit = defineEmits<{ 'go-basic': []; 'go-ask': []; 'go-home': []; updated: [persona: Record<string, any>] }>()

const tagInputEl = ref<HTMLInputElement>()
const tagDraft = ref('')
const isComposing = ref(false)
const localTags = ref<string[]>([])
const tagSaving = ref(false)
const tagSaved = ref(false)
const tagErr = ref('')

watch(
  () => props.persona?.manual_tags,
  (tags) => {
    localTags.value = Array.isArray(tags) ? [...tags] : []
  },
  { immediate: true },
)

const tagsDirty = computed(() => {
  const server = (props.persona?.manual_tags || []) as string[]
  return JSON.stringify(localTags.value) !== JSON.stringify(server)
})

const portraitSummary = computed(() => props.persona?.portrait_summary || '给自己贴几个标签，画像会随使用自动丰富。')
const suggestedTags = computed(() => {
  const list = (props.persona?.suggested_tags || []) as string[]
  const have = new Set(localTags.value.map(t => t.toLowerCase()))
  return list.filter(t => !have.has(String(t).toLowerCase()))
})
const systemTraits = computed(() => (props.persona?.system_traits || []) as any[])
const systemGroups = computed(() => {
  const groups = (props.persona?.trait_groups || []) as any[]
  return groups.filter(g => g.key !== 'manual')
})
const segments = computed(() => (props.persona?.segments || []) as any[])
const scores = computed(() => (props.persona?.scores || []) as any[])

function scoreRingStyle(v: number) {
  const pct = Math.max(0, Math.min(100, Number(v) || 0))
  const color = pct >= 75 ? 'var(--success)' : pct >= 45 ? 'var(--accent-gold)' : 'var(--accent-vermilion)'
  return { background: `conic-gradient(${color} ${pct * 3.6}deg, var(--bg-tertiary) ${pct * 3.6}deg)` }
}

const sources = computed(() => props.persona?.source_summary || [])
const recentEvents = computed(() => props.persona?.recent_events || [])
const eventTotal = computed(() => props.persona?.event_counts?.total ?? 0)
const updatedLabel = computed(() => formatTime(props.persona?.updated_at) || '—')

const SOURCE_LABELS: Record<string, string> = {
  user: '我添加的',
  career_persona_matrix: '行为识别',
  profile: '基本资料',
  behavior: '行为分析',
  resume: '简历解析',
}
function sourceLabel(s: string) { return SOURCE_LABELS[s] || s || '其他' }

const EVENT_LABELS: Record<string, string> = {
  chat_message: '讨论', article_search: '检索', data_query: '问数', job_view: '浏览岗位',
  resume_update: '简历', interview: '面试', assessment: '测评', search: '搜索',
}
function eventTypeLabel(t: string) { return EVENT_LABELS[t] || t }

function formatTime(t: string) {
  if (!t) return ''
  const d = new Date(t)
  return Number.isNaN(d.getTime()) ? t : d.toLocaleString('zh-CN', { hour12: false, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function commitTag() {
  const raw = tagDraft.value.trim().replace(/[，,]$/, '').trim()
  if (!raw) { tagDraft.value = ''; return }
  if (localTags.value.some(t => t.toLowerCase() === raw.toLowerCase())) {
    tagDraft.value = ''
    return
  }
  if (localTags.value.length >= 30) {
    tagErr.value = '最多 30 个标签'
    return
  }
  localTags.value.push(raw)
  tagDraft.value = ''
  tagErr.value = ''
}

function onTagKeydown(e: KeyboardEvent) {
  if (e.key === ',' || e.key === '，') { e.preventDefault(); commitTag() }
  else if (
    e.key === 'Backspace'
    && !e.isComposing
    && !isComposing.value
    && !tagDraft.value
    && localTags.value.length
  ) {
    localTags.value.pop()
  }
}

function removeTag(i: number) { localTags.value.splice(i, 1) }

function addSuggested(s: string) {
  tagDraft.value = s
  commitTag()
}

async function saveTags() {
  commitTag()
  tagSaving.value = true
  tagSaved.value = false
  tagErr.value = ''
  try {
    const res: any = await authApi.updatePersonaTags(localTags.value)
    if (res.code !== 200) throw new Error(res.message || '保存失败')
    const next = res.data?.persona || props.persona
    localTags.value = res.data?.manual_tags || localTags.value
    emit('updated', next)
    tagSaved.value = true
    setTimeout(() => (tagSaved.value = false), 2000)
  } catch (e: any) {
    tagErr.value = e?.message || '保存失败'
  } finally {
    tagSaving.value = false
  }
}
</script>

<style scoped>
.persona-panel { display: flex; flex-direction: column; gap: 18px; }
.state-box { padding: 40px; text-align: center; border: 1px dashed var(--border-light); background: var(--bg-secondary); }

.summary-card { padding: 20px 22px; background: linear-gradient(135deg, rgba(194,59,34,.05), rgba(184,151,90,.07)); border-left: 3px solid var(--accent-vermilion); }
.summary-text { margin: 0; line-height: 1.85; font-size: 15px; color: var(--text-primary); }
.action-link {
  display: inline-flex; padding: 6px 12px; border: 1px solid var(--border-light);
  background: var(--bg-card); font-size: 13px; color: var(--text-secondary); text-decoration: none;
}
.action-link:hover { border-color: var(--accent-vermilion); color: var(--accent-vermilion); }
.btn-link { cursor: pointer; font-family: inherit; }

/* 就业指数 + 人群 */
.insight-card { padding: 20px 22px; }
.scores-row { display: grid; grid-template-columns: repeat(3, 1fr); gap: 18px; }
.score-item { display: flex; align-items: center; gap: 12px; }
.score-ring {
  width: 52px; height: 52px; border-radius: 50%; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center; position: relative;
}
.score-ring::after { content: ''; position: absolute; inset: 5px; border-radius: 50%; background: var(--bg-card, #fff); }
.score-ring span { position: relative; z-index: 1; font-family: var(--font-serif); font-weight: 600; font-size: 15px; }
.score-meta { min-width: 0; }
.score-label { font-weight: 600; font-size: 14px; }
.score-hint { font-size: 11px; line-height: 1.5; margin-top: 2px; }

.seg-head { display: flex; align-items: baseline; justify-content: space-between; margin-bottom: 12px; }
.seg-title { font-family: var(--font-serif); font-weight: 600; font-size: 15px; }
.seg-list { display: flex; flex-wrap: wrap; gap: 10px; }
.seg-chip {
  display: inline-flex; flex-direction: column; padding: 7px 12px;
  border: 1px solid var(--border-light); background: var(--bg-secondary); line-height: 1.35;
}
.seg-label { font-weight: 600; font-size: 13px; }
.seg-reason { font-size: 11px; color: var(--text-tertiary); margin-top: 1px; }
.seg-direction { border-color: rgba(194,59,34,.35); background: rgba(194,59,34,.06); }
.seg-direction .seg-label { color: var(--accent-vermilion); }
.seg-stage { border-color: rgba(63,81,181,.32); background: rgba(63,81,181,.06); }
.seg-city { border-color: rgba(123,141,110,.4); background: rgba(123,141,110,.08); }
.seg-activity { border-color: rgba(184,151,90,.4); background: rgba(184,151,90,.08); }
.seg-foot { font-size: 12px; margin: 12px 0 0; line-height: 1.6; }

.persona-main { align-items: start; }
.card-desc { font-size: 13px; line-height: 1.75; margin: -8px 0 14px; }
.card-desc strong { color: var(--text-primary); font-weight: 600; }

.tag-card { border-color: rgba(194,59,34,.22); }

.chip-input {
  display: flex; flex-wrap: wrap; gap: 8px; align-items: center;
  min-height: 48px; padding: 10px 12px; border: 1px solid var(--border-color, #ddd);
  background: var(--bg-card); cursor: text;
}
.chip {
  display: inline-flex; align-items: center; gap: 4px; padding: 4px 8px 4px 12px;
  font-size: 14px; border: 1px solid var(--border-light); background: var(--bg-secondary);
}
.chip-manual { border-color: rgba(194,59,34,.35); color: var(--accent-vermilion); background: rgba(194,59,34,.06); }
.chip-x { border: none; background: none; cursor: pointer; color: inherit; opacity: .55; font-size: 16px; line-height: 1; padding: 0 2px; }
.chip-x:hover { opacity: 1; }
.chip-field { flex: 1; min-width: 140px; border: none; outline: none; background: transparent; font-size: 14px; }
.hint { font-size: 12px; margin: 8px 0 0; }

.suggest-block { margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--border-light); }
.suggest-label { font-size: 12px; display: block; margin-bottom: 8px; }
.suggest-row { display: flex; flex-wrap: wrap; gap: 8px; }
.suggest-btn {
  padding: 4px 10px; border: 1px dashed var(--border-light); background: var(--bg-primary);
  font-size: 13px; color: var(--text-secondary); cursor: pointer;
}
.suggest-btn:hover { border-color: var(--accent-vermilion); color: var(--accent-vermilion); }

.ok-msg { color: var(--success); font-size: 13px; }
.err-msg { color: var(--danger); font-size: 13px; }

.sys-group { margin-bottom: 16px; }
.sys-group:last-child { margin-bottom: 0; }
.sys-group-head { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; }
.sys-dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }
.sys-group-title { font-weight: 600; font-size: 14px; }
.sys-list { list-style: none; margin: 0; padding: 0; }
.sys-item {
  display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
  padding: 10px 0; border-bottom: 1px solid var(--border-light); font-size: 14px;
}
.sys-item:last-child { border-bottom: none; }
.sys-value { font-weight: 600; }
.sys-label { font-size: 12px; }
.sys-src { margin-left: auto; font-size: 11px; }
.sys-empty { padding: 16px 0; line-height: 1.75; font-size: 13px; }

.growth { padding: 0; }
.growth-summary {
  padding: 16px 20px; cursor: pointer; list-style: none;
  display: flex; justify-content: space-between; align-items: center;
  font-family: var(--font-serif); font-weight: 600; font-size: 14px;
}
.growth-summary::-webkit-details-marker { display: none; }
.growth-body { padding: 0 20px 18px; border-top: 1px solid var(--border-light); }

.event-list { display: flex; flex-direction: column; }
.event-row { display: flex; align-items: center; gap: 10px; padding: 9px 0; border-bottom: 1px solid var(--border-light); font-size: 13px; }
.event-row:last-child { border-bottom: none; }
.event-type { flex-shrink: 0; padding: 2px 7px; font-size: 11px; border: 1px solid var(--border-light); }
.event-type.done { color: var(--success); border-color: var(--success); }
.event-type.pending { color: var(--warning); border-color: var(--warning); }
.event-content { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text-secondary); }
.event-time { flex-shrink: 0; font-size: 11px; }

@media (max-width: 768px) {
  .persona-main { grid-template-columns: 1fr; }
  .scores-row { grid-template-columns: 1fr; gap: 12px; }
}
</style>
