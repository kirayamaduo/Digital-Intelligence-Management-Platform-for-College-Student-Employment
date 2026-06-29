<template>
  <div>
    <div class="card">
      <div class="card-header">
        <span class="card-title">我的投递</span>
        <span class="tag tag-info">求职进度追踪</span>
      </div>
      <p class="muted" style="margin-bottom:14px;font-size:13px;">
        从发现岗位到拿 Offer，记录每一步进展。在岗位详情页可「加入投递」。
      </p>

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
                <select v-model="editStatus[a.id]" class="form-input" style="width:140px;">
                  <option v-for="s in statuses" :key="s.value" :value="s.value">{{ s.label }}</option>
                </select>
              </div>
              <div style="flex:1;min-width:160px;">
                <label class="form-label">备注（可选）</label>
                <input v-model="editNote[a.id]" class="form-input" placeholder="如：已网申、收到笔试通知…" />
              </div>
              <button class="btn btn-primary btn-sm" @click="updateStatus(a)">保存状态</button>
              <router-link :to="`/jobs/${a.job_id}`" class="btn btn-sm">查看岗位</router-link>
              <router-link :to="interviewLink(a)" class="btn btn-sm">岗位面试训练</router-link>
              <button class="btn btn-sm" @click="remove(a.id)">删除</button>
            </div>
            <textarea v-model="editNotes[a.id]" class="form-input" rows="2" style="margin-top:10px;" placeholder="个人备注…" @blur="saveNotes(a)"></textarea>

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
const filter = ref('')
const loading = ref(false)
const expanded = ref<number | null>(null)
const editStatus = reactive<Record<number, string>>({})
const editNote = reactive<Record<number, string>>({})
const editNotes = reactive<Record<number, string>>({})
const msg = ref('')
const ok = ref(false)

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

async function fetchList() {
  loading.value = true
  try {
    const res: any = await api.get('/api/v1/applications')
    items.value = res.data || []
  } catch { items.value = [] } finally { loading.value = false }
}

async function updateStatus(a: any) {
  msg.value = ''
  try {
    const res: any = await api.put(`/api/v1/applications/${a.id}`, {
      status: editStatus[a.id],
      note: editNote[a.id] || '',
    })
    if (res.code !== 200) throw new Error(res.message)
    ok.value = true
    msg.value = '状态已更新'
    await fetchList()
  } catch (e: any) {
    ok.value = false
    msg.value = e?.message || '更新失败'
  }
}

async function saveNotes(a: any) {
  if (editNotes[a.id] === (a.notes || '')) return
  try {
    await api.put(`/api/v1/applications/${a.id}`, { notes: editNotes[a.id] })
    a.notes = editNotes[a.id]
  } catch { /* ignore */ }
}

async function remove(id: number) {
  if (!confirm('确定从投递列表移除？')) return
  try {
    await api.delete(`/api/v1/applications/${id}`)
    fetchList()
  } catch { /* ignore */ }
}

onMounted(() => { fetchStatuses(); fetchList() })
</script>

<style scoped>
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
