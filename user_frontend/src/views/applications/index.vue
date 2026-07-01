<template>
  <div>
    <div class="card">
      <div class="card-header">
        <span class="card-title">我的投递</span>
        <span class="tag tag-info">求职进度追踪</span>
      </div>
      <p class="muted" style="margin-bottom:14px;font-size:13px;">
        从发现岗位到拿 Offer，记录每一步进展。在岗位详情页或就业资讯列表可「加入投递」。
      </p>

      <div v-if="items.length" class="apply-summary">
        <div class="sum-card">
          <div class="sum-value">{{ items.length }}</div>
          <div class="sum-label">总投递</div>
        </div>
        <div class="sum-card">
          <div class="sum-value">{{ activeCount }}</div>
          <div class="sum-label">进行中</div>
        </div>
        <div class="sum-card">
          <div class="sum-value" style="color:var(--success);">{{ statusCount('offer') }}</div>
          <div class="sum-label">Offer</div>
        </div>
        <div class="sum-card">
          <div class="sum-value">{{ interviewingCount }}</div>
          <div class="sum-label">笔面试中</div>
        </div>
      </div>

      <div class="status-tabs">
        <button
          v-for="s in statusTabs"
          :key="s.value"
          class="feed-tab"
          :class="{ active: filter === s.value }"
          @click="setFilter(s.value)"
        >{{ s.label }}<span v-if="s.count" class="tab-count">{{ s.count }}</span></button>
      </div>

      <div v-if="loading" class="empty-state">加载中…</div>
      <div v-else-if="!filtered.length" class="empty-state">
        {{ filter ? '该状态下暂无投递' : '还没有投递记录，去就业资讯挑岗位吧' }}
        <div v-if="!filter" style="margin-top:12px;"><router-link to="/home">浏览岗位 →</router-link></div>
      </div>

      <div v-else class="apply-list">
        <div v-for="a in filtered" :key="a.id" class="apply-item">
          <div class="apply-main" @click="toggleExpand(a.id)">
            <div>
              <div class="apply-title">{{ a.job?.title || '岗位' }}</div>
              <div class="muted" style="font-size:13px;">{{ a.job?.company }} · {{ a.job?.city }}</div>
            </div>
            <span class="tag" :class="statusClass(a.status)">{{ a.status_label }}</span>
          </div>
          <div class="apply-meta muted">
            <span v-if="salaryOf(a.job)">{{ salaryOf(a.job) }}</span>
            <span v-if="a.resume_title">简历：{{ a.resume_title }}</span>
            <span>更新 {{ formatTime(a.updated_at) }}</span>
          </div>

          <div v-if="expanded === a.id" class="apply-detail">
            <div class="row" style="align-items:flex-end;gap:10px;flex-wrap:wrap;">
              <div>
                <label class="form-label">推进状态</label>
                <select v-model="editStatus[a.id]" class="form-input" style="width:130px;">
                  <option v-for="s in statuses" :key="s.value" :value="s.value">{{ s.label }}</option>
                </select>
              </div>
              <div>
                <label class="form-label">关联简历</label>
                <select v-model="editResume[a.id]" class="form-input" style="width:150px;">
                  <option :value="0">未关联</option>
                  <option v-for="r in resumes" :key="r.id" :value="r.id">{{ r.title || ('简历 #' + r.id) }}</option>
                </select>
              </div>
              <div style="flex:1;min-width:160px;">
                <label class="form-label">本次进展备注（写入时间线）</label>
                <input v-model="editNote[a.id]" class="form-input" placeholder="如：已网申、收到笔试通知…" @keyup.enter="updateStatus(a)" />
              </div>
              <button class="btn btn-primary btn-sm" :disabled="saving === a.id" @click="updateStatus(a)">{{ saving === a.id ? '保存中…' : '保存进展' }}</button>
              <router-link :to="`/jobs/${a.job_id}`" class="btn btn-sm">查看岗位</router-link>
              <router-link :to="interviewLink(a)" class="btn btn-sm">岗位面试训练</router-link>
              <button class="btn btn-sm btn-danger-text" @click="remove(a.id)">删除</button>
            </div>
            <label class="form-label" style="margin-top:10px;">个人备注（仅自己可见，失焦自动保存）</label>
            <textarea v-model="editNotes[a.id]" class="form-input" rows="2" placeholder="记录联系人、投递渠道、薪资沟通等长期信息…" @blur="saveNotes(a)"></textarea>

            <div v-if="a.timeline?.length" class="timeline">
              <div class="sources-title" style="margin-top:14px;">进度时间线</div>
              <div v-for="(t, i) in a.timeline" :key="i" class="tl-item">
                <span class="tl-dot"></span>
                <div>
                  <span class="tag tag-info" style="margin-right:6px;">{{ t.label || t.status }}</span>
                  <span class="muted" style="font-size:12px;">{{ formatTime(t.at) }}</span>
                  <div v-if="t.note" style="font-size:13px;margin-top:2px;">{{ t.note }}</div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
    <p v-if="msg" :style="{ color: ok ? 'var(--success)' : 'var(--danger)' }" style="font-size:13px;">{{ msg }}</p>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, reactive } from 'vue'
import api from '../../api'

const statuses = ref<{ value: string; label: string }[]>([])
const items = ref<any[]>([])
const resumes = ref<{ id: number; title: string }[]>([])
const filter = ref('')
const loading = ref(false)
const saving = ref<number | null>(null)
const expanded = ref<number | null>(null)
const editStatus = reactive<Record<number, string>>({})
const editResume = reactive<Record<number, number>>({})
const editNote = reactive<Record<number, string>>({})
const editNotes = reactive<Record<number, string>>({})
const msg = ref('')
const ok = ref(false)

const ACTIVE_STATUSES = ['saved', 'applied', 'written_test', 'interview']
const activeCount = computed(() => items.value.filter(a => ACTIVE_STATUSES.includes(a.status)).length)
const interviewingCount = computed(() => items.value.filter(a => a.status === 'written_test' || a.status === 'interview').length)
function statusCount(s: string) {
  return items.value.filter(a => a.status === s).length
}
let msgTimer: ReturnType<typeof setTimeout> | null = null
function flash(text: string, success = true) {
  ok.value = success
  msg.value = text
  if (msgTimer) clearTimeout(msgTimer)
  msgTimer = setTimeout(() => { msg.value = '' }, 3000)
}

const statusTabs = computed(() => {
  const counts: Record<string, number> = {}
  for (const a of items.value) counts[a.status] = (counts[a.status] || 0) + 1
  return [
    { value: '', label: '全部', count: items.value.length },
    ...statuses.value.map(s => ({ ...s, count: counts[s.value] || 0 })),
  ]
})

const filtered = computed(() => {
  if (!filter.value) return items.value
  return items.value.filter(a => a.status === filter.value)
})

function statusClass(s: string) {
  if (s === 'offer') return 'tag-success'
  if (s === 'rejected') return 'tag-danger'
  if (s === 'withdrawn') return 'tag-muted'
  if (s === 'interview' || s === 'written_test') return 'tag-warning'
  return 'tag-info'
}

function salaryOf(job: any) {
  if (!job) return ''
  const { salary_min, salary_max } = job
  if (!salary_min && !salary_max) return ''
  const a = salary_min ? Math.round(salary_min) : ''
  const b = salary_max ? Math.round(salary_max) : ''
  return `${a}${a && b ? '-' : ''}${b}K`
}

function formatTime(t: string) {
  if (!t) return ''
  const d = new Date(t)
  return Number.isNaN(d.getTime()) ? t : d.toLocaleString('zh-CN', { hour12: false, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function setFilter(v: string) {
  filter.value = v
}

function interviewLink(a: any) {
  return {
    path: '/interview',
    query: {
      job: a.job_id,
      position: a.job?.title || '',
    },
  }
}

function toggleExpand(id: number) {
  expanded.value = expanded.value === id ? null : id
  const a = items.value.find(x => x.id === id)
  if (a) {
    editStatus[id] = a.status
    editResume[id] = a.resume_id || 0
    editNotes[id] = a.notes || ''
    editNote[id] = ''
  }
}

async function fetchStatuses() {
  try {
    const res: any = await api.get('/api/v1/applications/statuses')
    statuses.value = res.data || []
  } catch { statuses.value = [] }
}

async function fetchResumes() {
  try {
    const res: any = await api.get('/api/v1/resume')
    resumes.value = res.data || []
  } catch { resumes.value = [] }
}

async function fetchList() {
  loading.value = true
  try {
    const res: any = await api.get('/api/v1/applications')
    items.value = res.data || []
  } catch { items.value = [] } finally { loading.value = false }
}

async function updateStatus(a: any) {
  if (saving.value === a.id) return
  saving.value = a.id
  try {
    const res: any = await api.put(`/api/v1/applications/${a.id}`, {
      status: editStatus[a.id],
      resume_id: editResume[a.id] || null,
      note: editNote[a.id] || '',
    })
    if (res.code !== 200) throw new Error(res.message)
    flash('进展已保存', true)
    editNote[a.id] = ''
    await fetchList()
  } catch (e: any) {
    flash(e?.message || '保存失败', false)
  } finally {
    saving.value = null
  }
}

async function saveNotes(a: any) {
  if (editNotes[a.id] === (a.notes || '')) return
  try {
    const res: any = await api.put(`/api/v1/applications/${a.id}`, { notes: editNotes[a.id] })
    if (res.code !== 200) throw new Error(res.message)
    a.notes = editNotes[a.id]
    flash('备注已保存', true)
  } catch (e: any) {
    flash(e?.message || '备注保存失败', false)
  }
}

async function remove(id: number) {
  if (!confirm('确定从投递列表移除？该操作不可恢复。')) return
  try {
    const res: any = await api.delete(`/api/v1/applications/${id}`)
    if (res.code !== 200) throw new Error(res.message)
    if (expanded.value === id) expanded.value = null
    flash('已从投递列表移除', true)
    await fetchList()
  } catch (e: any) {
    flash(e?.message || '删除失败', false)
  }
}

onMounted(() => { fetchStatuses(); fetchResumes(); fetchList() })
</script>

<style scoped>
.apply-summary { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 16px; }
.sum-card { border: 1px solid var(--border-light); border-radius: 8px; padding: 12px 14px; text-align: center; background: var(--bg-secondary, transparent); }
.sum-value { font-size: 22px; font-weight: 700; line-height: 1.1; }
.sum-label { font-size: 12px; color: var(--text-tertiary, #999); margin-top: 4px; }
.tag-muted { background: var(--border-light, #eee); color: var(--text-tertiary, #888); }
.btn-danger-text { color: var(--danger); }
@media (max-width: 560px) { .apply-summary { grid-template-columns: repeat(2, 1fr); } }
.status-tabs { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 16px; }
.tab-count { margin-left: 4px; opacity: 0.7; font-size: 11px; }
.apply-list { display: flex; flex-direction: column; gap: 12px; }
.apply-item { border: 1px solid var(--border-light); border-radius: 8px; padding: 14px 16px; }
.apply-main { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; cursor: pointer; }
.apply-title { font-weight: 600; font-size: 15px; }
.apply-meta { display: flex; gap: 14px; flex-wrap: wrap; font-size: 12px; margin-top: 8px; }
.apply-detail { margin-top: 14px; padding-top: 14px; border-top: 1px dashed var(--border-light); }
.timeline { margin-top: 8px; }
.tl-item { display: flex; gap: 10px; padding: 8px 0; border-left: 2px solid var(--border-light); margin-left: 6px; padding-left: 16px; position: relative; }
.tl-dot { position: absolute; left: -5px; top: 14px; width: 8px; height: 8px; border-radius: 50%; background: var(--accent-vermilion, #C23B22); }
.sources-title { font-size: 13px; font-weight: 600; color: var(--text-secondary); }
</style>
