<template>
  <div class="groups-page">
    <h2 class="section-title">群组管理</h2>
    <p class="muted" style="margin:-6px 0 18px;font-size:13px;">
      对讨论群进行集中治理：发布系统公告、封禁 / 解封、解散群组，以及查看成员、禁言、移出。
    </p>

    <div class="card">
      <div class="card-header"><span class="card-title">全部群组（{{ groups.length }}）</span>
        <button class="btn btn-sm" @click="load">刷新</button>
      </div>
      <div v-if="!groups.length" class="empty-state">暂无群组</div>
      <table v-else class="data-table">
        <thead>
          <tr><th>群名称</th><th>类型</th><th>成员</th><th>消息</th><th>公告</th><th>状态</th><th>操作</th></tr>
        </thead>
        <tbody>
          <tr v-for="g in groups" :key="g.id" :class="{ 'row-banned': !g.is_active }">
            <td>
              <div style="font-weight:600;">{{ g.name }}</div>
              <div class="muted" style="font-size:12px;">{{ (g.tags || []).slice(0,3).join('、') }}</div>
            </td>
            <td><span class="tag tag-default">{{ g.room_type === 'match_group' ? '智能匹配' : '普通群' }}</span></td>
            <td>{{ g.member_count }}</td>
            <td>{{ g.message_count }}</td>
            <td style="max-width:180px;">
              <span v-if="g.announcement" class="muted" style="font-size:12px;">{{ g.announcement }}</span>
              <span v-else class="muted" style="font-size:12px;">—</span>
            </td>
            <td>
              <span class="tag" :class="g.is_active ? 'tag-success' : 'tag-danger'">{{ g.is_active ? '正常' : '已封禁' }}</span>
            </td>
            <td class="actions">
              <button class="btn btn-text btn-sm" @click="openMembers(g)">成员</button>
              <button class="btn btn-text btn-sm" @click="openAnnounce(g)">公告</button>
              <button v-if="g.is_active" class="btn btn-text btn-sm" style="color:var(--warning,#c07a1a);" @click="banGroup(g)">封禁</button>
              <button v-else class="btn btn-text btn-sm" style="color:var(--accent-sage,#6b8e6b);" @click="unbanGroup(g)">解封</button>
              <button class="btn btn-text btn-sm" style="color:var(--danger);" @click="dissolveGroup(g)">解散</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 公告弹窗 -->
    <div v-if="announceFor" class="dialog-overlay" @click.self="announceFor = null">
      <div class="card dialog-card">
        <div class="card-header"><span class="card-title">系统群公告 · {{ announceFor.name }}</span>
          <button class="btn btn-text" @click="announceFor = null">关闭</button>
        </div>
        <div class="form-group">
          <label class="form-label">公告内容（发布后向全群广播）</label>
          <textarea v-model="announceText" class="form-input" rows="4" placeholder="例如：本群仅用于 2026 届求职交流，请勿发布广告。"></textarea>
        </div>
        <div class="dialog-actions">
          <button class="btn" @click="announceFor = null">取消</button>
          <button class="btn btn-primary" @click="submitAnnounce">发布公告</button>
        </div>
      </div>
    </div>

    <!-- 成员弹窗 -->
    <div v-if="membersFor" class="dialog-overlay" @click.self="membersFor = null">
      <div class="card dialog-card wide">
        <div class="card-header"><span class="card-title">成员管理 · {{ membersFor.name }}（{{ members.length }}）</span>
          <button class="btn btn-text" @click="membersFor = null">关闭</button>
        </div>
        <div v-if="!members.length" class="empty-state">暂无成员</div>
        <table v-else class="data-table">
          <thead><tr><th>用户</th><th>加入时间</th><th>状态</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="m in members" :key="m.user_id">
              <td>{{ m.nickname || m.username }} <span class="muted" style="font-size:12px;">@{{ m.username }}</span></td>
              <td class="muted" style="font-size:12px;">{{ formatTime(m.joined_at) }}</td>
              <td><span v-if="m.is_muted" class="tag tag-danger">已禁言</span><span v-else class="tag tag-success">正常</span></td>
              <td class="actions">
                <button v-if="!m.is_muted" class="btn btn-text btn-sm" @click="muteMember(m, true)">禁言</button>
                <button v-else class="btn btn-text btn-sm" style="color:var(--accent-sage,#6b8e6b);" @click="muteMember(m, false)">解除</button>
                <button class="btn btn-text btn-sm" style="color:var(--danger);" @click="kickMember(m)">移出</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import api from '../../api'

const groups = ref<any[]>([])
const announceFor = ref<any>(null)
const announceText = ref('')
const membersFor = ref<any>(null)
const members = ref<any[]>([])

function formatTime(t: string) {
  if (!t) return '—'
  const d = new Date(t)
  return Number.isNaN(d.getTime()) ? t : d.toLocaleString('zh-CN', { hour12: false, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

async function load() {
  try {
    const res: any = await api.get('/api/v1/admin/groups')
    groups.value = res.data?.items || []
  } catch { /* ignore */ }
}

function openAnnounce(g: any) {
  announceFor.value = g
  announceText.value = g.announcement || ''
}
async function submitAnnounce() {
  if (!announceFor.value) return
  try {
    await api.post(`/api/v1/admin/groups/${announceFor.value.id}/announce`, { content: announceText.value })
    announceFor.value = null
    await load()
  } catch (e: any) { alert(e?.message || '发布失败') }
}

async function banGroup(g: any) {
  if (!confirm(`确认封禁「${g.name}」？群成员将无法进入和发言。`)) return
  try { await api.post(`/api/v1/admin/groups/${g.id}/ban`); await load() } catch (e: any) { alert(e?.message || '操作失败') }
}
async function unbanGroup(g: any) {
  try { await api.post(`/api/v1/admin/groups/${g.id}/unban`); await load() } catch (e: any) { alert(e?.message || '操作失败') }
}
async function dissolveGroup(g: any) {
  if (!confirm(`确认解散「${g.name}」？将清空全部成员（历史消息保留）。此操作不可撤销。`)) return
  try { await api.delete(`/api/v1/admin/groups/${g.id}`); await load() } catch (e: any) { alert(e?.message || '操作失败') }
}

async function openMembers(g: any) {
  membersFor.value = g
  members.value = []
  try {
    const res: any = await api.get(`/api/v1/admin/groups/${g.id}/members`)
    members.value = res.data?.members || []
  } catch { /* ignore */ }
}
async function muteMember(m: any, mute: boolean) {
  try {
    await api.post(`/api/v1/admin/groups/${membersFor.value.id}/members/${m.user_id}/${mute ? 'mute' : 'unmute'}`)
    m.is_muted = mute
  } catch (e: any) { alert(e?.message || '操作失败') }
}
async function kickMember(m: any) {
  if (!confirm(`确认将「${m.nickname || m.username}」移出群组？`)) return
  try {
    await api.delete(`/api/v1/admin/groups/${membersFor.value.id}/members/${m.user_id}`)
    members.value = members.value.filter(x => x.user_id !== m.user_id)
    await load()
  } catch (e: any) { alert(e?.message || '操作失败') }
}

onMounted(load)
</script>

<style scoped>
.data-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.data-table th, .data-table td { padding: 10px 12px; border-bottom: 1px solid var(--border-light); text-align: left; vertical-align: top; }
.data-table th { font-size: 12px; color: var(--text-tertiary); font-weight: 600; }
.row-banned { opacity: 0.6; }
.actions { display: flex; gap: 4px; flex-wrap: wrap; }
.tag-default { background: var(--bg-tertiary); color: var(--text-secondary); }
.tag-success { background: rgba(107,142,107,0.15); color: var(--accent-sage, #6b8e6b); }
.tag-danger { background: rgba(200,60,60,0.12); color: var(--danger, #c33); }
.dialog-card { width: min(460px, calc(100vw - 32px)); margin: auto; position: relative; top: 50%; transform: translateY(-50%); }
.dialog-card.wide { width: min(640px, calc(100vw - 32px)); max-height: 80vh; overflow-y: auto; }
.dialog-actions { display: flex; gap: 12px; justify-content: flex-end; margin-top: 8px; }
</style>
