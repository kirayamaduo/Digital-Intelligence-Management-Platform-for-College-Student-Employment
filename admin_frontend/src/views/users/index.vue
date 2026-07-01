<template>
  <div class="users-page">
    <div class="card" style="padding:0;">
      <table class="data-table">
        <thead>
          <tr>
            <th class="id-col">ID</th>
            <th>用户</th>
            <th class="role-col">身份</th>
            <th class="status-col">状态</th>
            <th>画像概览</th>
            <th class="date-col">注册</th>
            <th class="action-col">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="user in users" :key="user.id">
            <td>{{ user.id }}</td>
            <td>
              <div class="user-cell">
                <strong>{{ user.nickname || user.username }}</strong>
                <small>{{ user.username }} · {{ user.email }}</small>
              </div>
            </td>
            <td>
              <span class="tag" :class="user.role === 'admin' ? 'tag-info' : ''">
                {{ user.role === 'admin' ? '管理员' : '用户' }}
              </span>
            </td>
            <td>
              <span class="status-dot" :class="user.status === 'active' ? '' : 'inactive'"></span>
              {{ user.status === 'active' ? '正常' : user.status === 'disabled' ? '禁用' : '封禁' }}
            </td>
            <td>
              <div class="persona-summary">
                <span>{{ listPersonaHeadline(user) }}</span>
                <small>{{ personaMeta(user) }}</small>
              </div>
            </td>
            <td style="font-size:13px;color:var(--text-tertiary)">{{ formatDate(user.created_at) }}</td>
            <td>
              <div class="action-stack">
                <button class="btn btn-text btn-sm" @click="viewPersona(user)">画像</button>
                <button class="btn btn-text btn-sm" @click="editUser(user)">编辑</button>
                <button 
                  class="btn btn-text btn-sm" 
                  :style="{color: user.status === 'active' ? 'var(--warning)' : 'var(--success)'}"
                  @click="toggleStatus(user)"
                >
                  {{ user.status === 'active' ? '禁用' : '启用' }}
                </button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
      <div style="padding:16px;display:flex;justify-content:space-between;align-items:center;border-top:1px solid var(--border-light);">
        <span style="font-size:13px;color:var(--text-tertiary);font-family:var(--font-sans);">
          共 {{ total }} 条
        </span>
        <div style="display:flex;gap:8px;">
          <button class="btn btn-sm" :disabled="page <= 1" @click="page--; fetchUsers()">上一页</button>
          <span style="padding:6px 12px;font-size:13px;font-family:var(--font-sans);color:var(--text-secondary);">第 {{ page }} / {{ totalPages }} 页</span>
          <button class="btn btn-sm" :disabled="page >= totalPages" @click="page++; fetchUsers()">下一页</button>
        </div>
      </div>
    </div>

    <div v-if="showPersonaDialog" class="dialog-overlay" @click.self="showPersonaDialog = false">
      <div class="card persona-dialog">
        <div class="card-header">
          <span class="card-title">用户画像 - {{ personaUser?.nickname || personaUser?.username }}</span>
          <div class="dialog-actions">
            <button
              class="btn btn-sm btn-primary"
              :disabled="!canProcessPersonaEvents"
              @click="processPersona"
            >
              {{ personaProcessing ? '处理中...' : '处理画像事件' }}
            </button>
            <button class="btn btn-text" @click="showPersonaDialog = false">关闭</button>
          </div>
        </div>

        <div v-if="personaLoading" class="empty-cell">加载中...</div>
        <div v-else class="persona-detail">
          <div v-if="personaEventCounts.pending > 0" class="notice-line">
            还有 {{ personaEventCounts.pending }} 条来源事件待入画像，处理后矩阵会继续补全。
          </div>
          <div class="persona-metrics">
            <div>
              <span>标签数</span>
              <strong>{{ personaData.tag_count || 0 }}</strong>
            </div>
            <div>
              <span>平均置信</span>
              <strong>{{ personaData.average_confidence || 0 }}</strong>
            </div>
            <div>
              <span>更新时间</span>
              <strong>{{ formatDate(personaData.updated_at) }}</strong>
            </div>
          </div>

          <div class="persona-section">
            <h4>职业意向</h4>
            <div class="intent-grid">
              <div v-for="(value, key) in personaData.career_intent || {}" :key="key">
                <span>{{ intentLabel(String(key)) }}</span>
                <strong>{{ value || '-' }}</strong>
              </div>
              <div v-if="!Object.keys(personaData.career_intent || {}).length" class="muted">暂无意向标签</div>
            </div>
          </div>

          <div class="persona-section">
            <h4>技能画像</h4>
            <div class="chip-list">
              <span v-for="skill in (personaData.hard_skills || []).slice(0, 12)" :key="skill.name" class="chip">
                {{ skill.name }} · {{ skill.score ?? '-' }}
              </span>
              <span v-if="!(personaData.hard_skills || []).length" class="muted">暂无技能标签</span>
            </div>
          </div>

          <div class="persona-section">
            <h4>画像标签矩阵</h4>
            <table class="data-table mini-table">
              <thead>
                <tr><th>标签</th><th>值</th><th>分数</th><th>来源</th></tr>
              </thead>
              <tbody>
                <tr v-for="tag in (personaData.top_tags || []).slice(0, 10)" :key="tag.key">
                  <td>{{ tag.key }}</td>
                  <td>{{ tag.value }}</td>
                  <td>{{ tag.score }}</td>
                  <td>{{ tag.source }}</td>
                </tr>
                <tr v-if="!(personaData.top_tags || []).length">
                  <td colspan="4" class="empty-cell">暂无画像标签</td>
                </tr>
              </tbody>
            </table>
          </div>

          <div class="persona-section">
            <h4>最近画像来源</h4>
            <table class="data-table mini-table">
              <thead>
                <tr><th>类型</th><th>来源</th><th>状态</th><th>内容</th></tr>
              </thead>
              <tbody>
                <tr v-for="event in personaEvents.slice(0, 8)" :key="event.id">
                  <td>{{ eventTypeText(event.event_type) }}</td>
                  <td>{{ sourceText(event.source) }}</td>
                  <td>{{ event.processed ? '已入画像' : '待处理' }}</td>
                  <td class="source-content">{{ event.content }}</td>
                </tr>
                <tr v-if="!personaEvents.length">
                  <td colspan="4" class="empty-cell">暂无来源事件</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>

    <!-- 编辑对话框 -->
    <div v-if="showDialog" class="dialog-overlay" @click.self="showDialog = false">
      <div class="card edit-dialog">
        <div class="card-header">
          <span class="card-title">编辑用户 - {{ editingUser?.username }}</span>
          <button class="btn btn-text" @click="showDialog = false">关闭</button>
        </div>
        <form @submit.prevent="saveUser">
          <div class="form-group">
            <label class="form-label">昵称</label>
            <input v-model="editForm.nickname" class="form-input" />
          </div>
          <div class="form-group">
            <label class="form-label">邮箱</label>
            <input v-model="editForm.email" class="form-input" />
          </div>
          <div class="readonly-profile">
            <div class="readonly-profile-head">
              <span>画像字段</span>
              <small>仅展示，不在用户编辑中修改</small>
            </div>
            <div class="readonly-grid">
              <div>
                <span>专业</span>
                <strong>{{ displayValue(editingUser?.major) }}</strong>
              </div>
              <div>
                <span>目标岗位</span>
                <strong>{{ displayValue(editingUser?.target_position) }}</strong>
              </div>
              <div>
                <span>目标城市</span>
                <strong>{{ displayValue(editingUser?.target_city) }}</strong>
              </div>
              <div>
                <span>当前阶段</span>
                <strong>{{ displayValue(editingUser?.current_stage) }}</strong>
              </div>
            </div>
          </div>
          <div style="display:flex;gap:12px;justify-content:flex-end;margin-top:24px;">
            <button type="button" class="btn" @click="showDialog = false">取消</button>
            <button type="submit" class="btn btn-primary">保存</button>
          </div>
        </form>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import api from '../../api'
import type { User } from '../../types'
import { formatBeijingTime } from '../../utils/time'

const users = ref<User[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 15

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))

const showDialog = ref(false)
const editingUser = ref<User | null>(null)
const showPersonaDialog = ref(false)
const personaLoading = ref(false)
const personaUser = ref<any>(null)
const personaData = ref<any>({})
const personaEvents = ref<any[]>([])
const personaEventCounts = ref<any>({ total: 0, pending: 0, processed: 0 })
const personaProcessing = ref(false)
const canProcessPersonaEvents = computed(() => !personaProcessing.value && Number(personaEventCounts.value.pending || 0) > 0)
const editForm = ref({
  nickname: '',
  email: '',
})

async function fetchUsers() {
  try {
    const res: any = await api.get('/api/v1/users', { params: { page: page.value, page_size: pageSize } })
    users.value = res.data.items || []
    total.value = res.data.total || 0
  } catch {
    users.value = []
    total.value = 0
  }
}

function personaSkills(user: any) {
  const skills = user.persona?.hard_skills || []
  if (skills.length) return skills.map((item: any) => item.name).filter(Boolean)
  return user.skills || []
}

function listPersonaHeadline(user: any) {
  const intent = user.persona?.career_intent || {}
  const target = intent.target_position || user.target_position
  const skills = personaSkills(user).slice(0, 2)
  if (target && skills.length) return `${target} · ${skills.join('、')}`
  if (target) return target
  return skills.join('、') || '暂无画像'
}

function personaMeta(user: any) {
  const persona = user.persona || {}
  const count = persona.tag_count || 0
  const confidence = persona.average_confidence || 0
  const skillCount = personaSkills(user).length
  if (!count && !confidence) return skillCount ? `基础画像 · ${skillCount} 项技能` : '未生成画像'
  return `${count} 个标签 · ${skillCount} 项技能`
}

async function viewPersona(user: User) {
  showPersonaDialog.value = true
  personaLoading.value = true
  personaUser.value = user
  personaData.value = user.persona || {}
  personaEvents.value = []
  personaEventCounts.value = { total: 0, pending: 0, processed: 0 }
  try {
    const res: any = await api.get(`/api/v1/users/${user.id}`)
    personaUser.value = res.data
    personaData.value = res.data.persona || {}
    personaEvents.value = res.data.persona_events || []
    personaEventCounts.value = res.data.persona_event_counts || personaEventCounts.value
  } finally {
    personaLoading.value = false
  }
}

async function processPersona() {
  if (!personaUser.value?.id) return
  personaProcessing.value = true
  try {
    const res: any = await api.post(`/api/v1/users/${personaUser.value.id}/persona/process`)
    const user = res.data?.user
    if (user) {
      personaUser.value = user
      personaData.value = user.persona || {}
      personaEvents.value = user.persona_events || []
      personaEventCounts.value = user.persona_event_counts || personaEventCounts.value
      const idx = users.value.findIndex(item => item.id === user.id)
      if (idx >= 0) users.value[idx] = { ...users.value[idx], ...user }
    }
  } finally {
    personaProcessing.value = false
  }
}

function editUser(user: User) {
  editingUser.value = user
  editForm.value = {
    nickname: user.nickname || '',
    email: user.email || '',
  }
  showDialog.value = true
}

async function saveUser() {
  if (!editingUser.value) return
  try {
    await api.put(`/api/v1/users/${editingUser.value.id}`, {
      nickname: editForm.value.nickname,
      email: editForm.value.email,
    })
    showDialog.value = false
    fetchUsers()
  } catch {}
}

async function toggleStatus(user: User) {
  const newStatus = user.status === 'active' ? 'disabled' : 'active'
  try {
    await api.put(`/api/v1/users/${user.id}/status`, { status: newStatus })
    fetchUsers()
  } catch {}
}

function formatDate(dateStr: string) {
  return formatBeijingTime(dateStr)
}

function displayValue(value?: string | null) {
  return value && String(value).trim() ? value : '未填写'
}

function intentLabel(key: string) {
  const map: Record<string, string> = {
    target_position: '目标岗位',
    target_city: '目标城市',
    preferred_cities: '偏好城市',
    current_stage: '当前阶段',
    major: '专业',
    industry: '行业',
    salary_expectation: '薪资期望'
  }
  return map[key] || key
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

onMounted(fetchUsers)
</script>

<style scoped>
.users-page :deep(.data-table) {
  table-layout: fixed;
}

.users-page :deep(.data-table th),
.users-page :deep(.data-table td) {
  vertical-align: middle;
}

.id-col {
  width: 64px;
}

.role-col,
.status-col {
  width: 96px;
}

.date-col {
  width: 112px;
}

.action-col {
  width: 160px;
}

.user-cell {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.user-cell strong,
.persona-summary span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.user-cell small {
  color: var(--text-tertiary);
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.persona-summary {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  max-width: 360px;
}

.persona-summary small,
.muted {
  color: var(--text-tertiary);
  font-size: 12px;
}

.action-stack {
  display: flex;
  align-items: center;
  gap: 8px;
  white-space: nowrap;
}

.dialog-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.dialog-overlay {
  position: fixed;
  inset: 0;
  z-index: 1000;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: rgba(43, 42, 39, 0.36);
}

.edit-dialog {
  width: min(520px, calc(100vw - 48px));
  max-height: calc(100vh - 48px);
  overflow: auto;
}

.readonly-profile {
  margin-top: 8px;
  border: 1px solid var(--border-light);
  background: var(--bg-secondary);
  padding: 12px;
}

.readonly-profile-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.readonly-profile-head span {
  font-weight: 600;
}

.readonly-profile-head small,
.readonly-grid span {
  color: var(--text-tertiary);
  font-size: 12px;
}

.readonly-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.readonly-grid div {
  min-width: 0;
  border: 1px solid var(--border-light);
  background: var(--bg-primary);
  padding: 9px 10px;
}

.readonly-grid span,
.readonly-grid strong {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.readonly-grid strong {
  margin-top: 4px;
  font-size: 13px;
  font-weight: 600;
}

.notice-line {
  border: 1px solid var(--warning);
  color: var(--warning);
  padding: 9px 12px;
  font-size: 13px;
}

.persona-dialog {
  width: min(980px, calc(100vw - 48px));
  max-height: calc(100vh - 72px);
  margin: 36px auto;
  overflow: auto;
}

.persona-detail {
  display: grid;
  gap: 18px;
}

.persona-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.persona-metrics > div {
  border: 1px solid var(--border-light);
  padding: 12px 14px;
}

.persona-metrics span {
  display: block;
  color: var(--text-tertiary);
  font-size: 12px;
  margin-bottom: 6px;
}

.persona-metrics strong {
  font-size: 18px;
}

.persona-section h4 {
  margin: 0 0 10px;
  font-size: 14px;
}

.intent-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.intent-grid > div {
  border: 1px solid var(--border-light);
  padding: 10px 12px;
}

.intent-grid span {
  display: block;
  color: var(--text-tertiary);
  font-size: 12px;
  margin-bottom: 4px;
}

.chip-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.chip {
  border: 1px solid var(--border-color);
  padding: 4px 9px;
  font-size: 12px;
}

.mini-table {
  font-size: 13px;
}

.source-content {
  max-width: 360px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

@media (max-width: 900px) {
  .persona-metrics,
  .intent-grid {
    grid-template-columns: 1fr;
  }
}
</style>
