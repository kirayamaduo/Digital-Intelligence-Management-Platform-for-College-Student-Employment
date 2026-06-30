<template>
  <div class="chat-shell">
    <!-- 左：会话列表 -->
    <div class="chat-left">
      <div style="padding:16px 16px 0;border-bottom:1px solid var(--border-light);">
        <div class="feed-tabs" style="margin-bottom:0;">
          <button class="feed-tab" :class="{ active: tab === 'group' }" @click="switchTab('group')">群聊</button>
          <button class="feed-tab" :class="{ active: tab === 'single' }" @click="switchTab('single')">单聊</button>
        </div>
      </div>

      <!-- 群聊列表 -->
      <div v-if="tab === 'group'" style="flex:1;overflow-y:auto;">
        <div v-if="!rooms.length" class="empty-state" style="padding:40px 0;font-size:13px;">暂无讨论群</div>
        <div v-for="room in rooms" :key="room.id"
          class="room-item" :class="{ active: current?.id === room.id }" @click="selectGroup(room)">
          <div class="row" style="justify-content:space-between;flex-wrap:nowrap;">
            <div>
              <div style="font-size:14px;font-weight:600;">{{ room.name }}</div>
              <div class="muted" style="font-size:12px;margin-top:2px;">
                {{ room.member_count }} 人 · {{ (room.tags || []).slice(0,2).join('、') }}
              </div>
            </div>
            <button v-if="!room.is_member" class="btn btn-sm" style="font-size:11px;padding:2px 10px;" @click.stop="joinRoom(room)">加入</button>
          </div>
        </div>
      </div>

      <!-- 单聊列表 -->
      <div v-else style="flex:1;overflow-y:auto;">
        <div v-if="!directs.length" class="empty-state" style="padding:40px 0;font-size:13px;line-height:2;">暂无单聊<br>在「好友」页向同学发消息</div>
        <div v-for="c in directs" :key="c.id"
          class="room-item" :class="{ active: current?.id === c.id }" @click="selectDirect(c)">
          <div style="font-size:14px;font-weight:600;">{{ c.peer_name }}</div>
          <div class="muted" style="font-size:12px;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{{ c.last_message || '开始聊天' }}</div>
        </div>
      </div>

      <div v-if="tab === 'group'" style="padding:12px 16px;border-top:1px solid var(--border-light);">
        <button class="btn btn-sm" style="width:100%;justify-content:center;" @click="showCreate = true">+ 创建讨论群</button>
      </div>
    </div>

    <!-- 右：聊天区 -->
    <div class="chat-right">
      <template v-if="current">
        <div style="padding:16px 24px;border-bottom:1px solid var(--border-light);">
          <div class="row" style="justify-content:space-between;">
            <div>
              <h3 style="margin:0;font-size:16px;">{{ current.title }}</h3>
              <p class="muted" style="font-size:12px;margin:4px 0 0;">
                <template v-if="current.isSingle">单聊会话</template>
                <template v-else>{{ current.description }} · {{ members.length }} 位成员</template>
              </p>
            </div>
            <button v-if="!current.isSingle && !current.is_member" class="btn btn-sm btn-primary" @click="joinRoom(current)">加入群聊</button>
          </div>
          <div v-if="!current.isSingle && members.length" class="member-row">
            <span v-for="m in visibleMembers" :key="m.id" class="tag member-tag">{{ m.nickname || m.username }}</span>
            <span v-if="hiddenMemberCount > 0" class="member-more">等 {{ hiddenMemberCount }} 位成员</span>
          </div>
        </div>

        <div ref="msgBox" style="flex:1;overflow-y:auto;padding:16px 24px;">
          <div v-if="!current.isSingle && agents.length" class="skill-trace mention-help">
            <code style="background:var(--bg-tertiary);padding:1px 4px;">@员工名 问题</code> 召唤单个；<code style="background:var(--bg-tertiary);padding:1px 4px;">@团队 问题</code> 让协调员自动组队分工+综合；也可同时 @ 多个，或 <code style="background:var(--bg-tertiary);padding:1px 4px;">@资料查询员 爬取 https://…</code> 采集新网站：
            <span v-for="a in agents" :key="a.id" class="tag" style="margin:2px;cursor:pointer;" @click="mention(a.name)">@{{ a.name }}</span>
          </div>
          <div v-if="!messages.length" class="empty-state">暂无消息，发送第一条消息吧</div>
          <div v-for="m in messages" :key="m.client_id || m.id" class="msg-row" :style="{ textAlign: isMe(m) ? 'right' : 'left' }">
            <div class="msg-meta">
              <span v-if="m.user_id === 0" style="color:var(--accent-sage);font-weight:600;">AI</span>
              <span v-else>{{ m.nickname || m.username || '用户' }}</span>
              <span style="margin-left:8px;">{{ formatTime(m.created_at) }}</span>
            </div>
            <div class="msg-bubble" :class="m.user_id === 0 ? 'agent' : (isMe(m) ? 'me' : 'them')">
              <div v-if="m.user_id === 0" class="ai-markdown" v-html="renderAi(m.content)"></div>
              <template v-else>{{ m.content }}</template>
            </div>
          </div>
        </div>

        <div style="padding:12px 24px;border-top:1px solid var(--border-light);" class="row">
          <input v-model="newMessage" class="form-input" style="flex:1;" placeholder="输入消息…" @keyup.enter="send" />
          <button class="btn btn-primary" @click="send" :disabled="!wsConnected">{{ wsConnected ? '发送' : '连接中…' }}</button>
        </div>
      </template>
      <template v-else>
        <div class="empty-state" style="margin:auto;">选择一个会话<br>或在「好友」中发起私聊</div>
      </template>
    </div>

    <!-- 创建群弹窗 -->
    <div v-if="showCreate" class="dialog-overlay" @click.self="showCreate = false">
      <div class="card" style="width:min(420px,calc(100vw - 32px));">
        <div class="card-header"><span class="card-title">创建讨论群</span><button class="btn btn-text" @click="showCreate = false">关闭</button></div>
        <form @submit.prevent="createRoom">
          <div class="form-group"><label class="form-label">群组名称</label><input v-model="roomForm.name" class="form-input" required placeholder="如：成都前端求职群" /></div>
          <div class="form-group"><label class="form-label">描述</label><input v-model="roomForm.description" class="form-input" placeholder="群组简介…" /></div>
          <div class="form-group"><label class="form-label">标签（逗号分隔）</label><input v-model="roomForm.tagsText" class="form-input" placeholder="成都, 前端, 2026届" /></div>
          <div class="row" style="justify-content:flex-end;">
            <button type="button" class="btn" @click="showCreate = false">取消</button>
            <button type="submit" class="btn btn-primary">创建</button>
          </div>
        </form>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, nextTick, onMounted, onUnmounted, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../../api'
import { useAuthStore } from '../../stores/auth'
import { renderAiMarkdown } from '../../utils/markdown'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

const tab = ref<'group' | 'single'>('group')
const rooms = ref<any[]>([])
const directs = ref<any[]>([])
const current = ref<any>(null)
const members = ref<any[]>([])
const messages = ref<any[]>([])
const newMessage = ref('')
const agents = ref<any[]>([])
const msgBox = ref<HTMLDivElement>()
const showCreate = ref(false)
const roomForm = ref({ name: '', description: '', tagsText: '' })

let ws: WebSocket | null = null
let localMessageSeq = 0
const wsConnected = ref(false)
const visibleMembers = computed(() => members.value.slice(0, 8))
const hiddenMemberCount = computed(() => Math.max(0, members.value.length - visibleMembers.value.length))

const currentUserId = () => authStore.user?.id || 0
function isMe(m: any) { return m.user_id === currentUserId() && m.user_id !== 0 }

function switchTab(t: 'group' | 'single') {
  tab.value = t
  if (t === 'single') fetchDirects()
  else fetchRooms()
}

async function fetchRooms() {
  try { const res: any = await api.get('/api/v1/chat/rooms'); rooms.value = res.data || [] }
  catch { rooms.value = [] }
}
async function fetchDirects() {
  try { const res: any = await api.get('/api/v1/portal/direct'); directs.value = res.data || [] }
  catch { directs.value = [] }
}
async function fetchAgents() {
  try { const res: any = await api.get('/api/v1/agents'); agents.value = res.data || [] }
  catch { agents.value = [] }
}

async function selectGroup(room: any) {
  current.value = { id: room.id, title: room.name, description: room.description, isSingle: false, is_member: room.is_member }
  await openRoom(room.id, false)
}
async function selectDirect(c: any) {
  current.value = { id: c.id, title: c.peer_name, isSingle: true, is_member: true }
  await openRoom(c.id, true)
}

async function openRoom(roomId: number, isSingle: boolean) {
  messages.value = []
  members.value = []
  if (ws) { ws.close(); ws = null }
  if (!isSingle) {
    await fetchRoomDetail(roomId)
    if (!current.value?.is_member) return
  }
  try {
    const res: any = await api.get(`/api/v1/chat/rooms/${roomId}/messages`, { params: { page: 1, page_size: 50 } })
    messages.value = res.data?.items || []
  } catch {}
  connectWS(roomId)
  scrollBottom()
}

async function fetchRoomDetail(roomId: number) {
  try {
    const res: any = await api.get(`/api/v1/chat/rooms/${roomId}`)
    members.value = res.data?.members || []
    if (current.value) current.value.is_member = res.data?.is_member !== false
  } catch {}
}

async function joinRoom(room: any) {
  try {
    await api.post(`/api/v1/chat/rooms/${room.id}/join`)
    room.is_member = true
    await fetchRooms()
    selectGroup(rooms.value.find(r => r.id === room.id) || room)
  } catch {}
}

function connectWS(roomId: number) {
  const token = localStorage.getItem('access_token')
  if (!token) return
  if (ws) { ws.close(); ws = null }
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  ws = new WebSocket(`${protocol}//${window.location.host}/ws/chat/${roomId}?token=${encodeURIComponent(token)}`)
  ws.onopen = () => { wsConnected.value = true; ws?.send(JSON.stringify({ type: 'auth', token })) }
  ws.onmessage = (event) => {
    const data = JSON.parse(event.data)
    if (data.type === 'message') {
      upsert({ id: data.id, client_id: data.client_id, user_id: data.user_id, username: data.username, content: data.content, created_at: data.timestamp, display_order: data.display_order })
    } else if (data.type === 'agent_reply') {
      upsert({ id: data.id, user_id: 0, username: data.agent_name, content: data.content, created_at: data.timestamp, display_order: data.display_order })
    } else if (data.type === 'agent_reply_start') {
      upsert({
        id: data.client_id,
        client_id: data.client_id,
        user_id: 0,
        username: data.agent_name,
        content: data.content || `[${data.agent_name}] `,
        created_at: data.timestamp,
        display_order: data.display_order,
        streaming: true,
      })
    } else if (data.type === 'agent_reply_delta') {
      const idx = messages.value.findIndex(m => m.client_id === data.client_id)
      if (idx >= 0) {
        messages.value[idx].content += data.delta || ''
        messages.value = [...messages.value]
        scrollBottom()
      }
    } else if (data.type === 'agent_reply_done') {
      upsert({
        id: data.id,
        client_id: data.client_id,
        user_id: 0,
        username: data.agent_name,
        content: data.content,
        created_at: data.timestamp,
        display_order: data.display_order,
        streaming: false,
      })
    } else if (data.type === 'system' || data.type === 'error') {
      upsert({ id: Date.now(), user_id: 0, username: '系统', content: data.content || data.message, created_at: new Date().toISOString(), display_order: Date.now() })
    }
  }
  ws.onclose = () => { wsConnected.value = false; ws = null }
  ws.onerror = () => { wsConnected.value = false }
}

function upsert(msg: any) {
  const idx = msg.client_id
    ? messages.value.findIndex(m => m.client_id === msg.client_id)
    : (msg.id ? messages.value.findIndex(m => m.id === msg.id) : -1)
  if (idx >= 0) messages.value[idx] = { ...messages.value[idx], ...msg }
  else messages.value.push(msg)
  messages.value.sort((a, b) => Number(a.display_order ?? a.id ?? 0) - Number(b.display_order ?? b.id ?? 0))
  if (current.value?.isSingle && msg.content) {
    const row = directs.value.find(d => d.id === current.value.id)
    if (row) {
      row.last_message = msg.content
      row.last_time = msg.created_at || msg.timestamp
      directs.value.sort((a, b) => (b.last_time || '').localeCompare(a.last_time || ''))
    }
  }
  scrollBottom()
}

function send() {
  if (!newMessage.value.trim() || !ws || !wsConnected.value) return
  localMessageSeq += 1
  ws.send(JSON.stringify({
    type: 'message',
    content: newMessage.value,
    client_id: `user-msg-${Date.now()}-${localMessageSeq}`,
  }))
  newMessage.value = ''
}

function mention(name: string) { newMessage.value = `@${name} ` }
function renderAi(text: string) { return renderAiMarkdown(text) }

async function createRoom() {
  try {
    const tags = roomForm.value.tagsText ? roomForm.value.tagsText.split(',').map(s => s.trim()).filter(Boolean) : []
    await api.post('/api/v1/portal/rooms', { name: roomForm.value.name, description: roomForm.value.description, tags })
    showCreate.value = false
    roomForm.value = { name: '', description: '', tagsText: '' }
    fetchRooms()
  } catch {}
}

function formatTime(t: string) {
  if (!t) return ''
  const d = new Date(t)
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleTimeString('zh-CN', { hour12: false, hour: '2-digit', minute: '2-digit' })
}
function scrollBottom() { nextTick(() => { if (msgBox.value) msgBox.value.scrollTop = msgBox.value.scrollHeight }) }

onMounted(async () => {
  fetchAgents()
  const peer = route.query.peer ? Number(route.query.peer) : null
  const dm = route.query.dm ? Number(route.query.dm) : null

  if (peer) {
    tab.value = 'single'
    try {
      const res: any = await api.post(`/api/v1/portal/direct/${peer}`)
      if (res.code === 200 && res.data?.id) {
        await fetchDirects()
        const conv = directs.value.find(c => c.id === res.data.id) || res.data
        selectDirect({ ...conv, id: res.data.id, peer_name: res.data.peer_name })
        router.replace({ path: '/chat', query: { dm: String(res.data.id) } })
        return
      }
    } catch { /* fall through */ }
  }

  if (dm) {
    tab.value = 'single'
    await fetchDirects()
    const conv = directs.value.find(c => c.id === dm)
    if (conv) selectDirect(conv)
    else selectDirect({ id: dm, peer_name: '单聊' })
  } else {
    fetchRooms()
  }
})
onUnmounted(() => { if (ws) ws.close() })
</script>

<style scoped>
.chat-shell {
  display: grid;
  grid-template-columns: 360px minmax(0, 1fr);
  height: calc(100vh - 150px);
  min-height: 560px;
  max-height: calc(100vh - 150px);
  overflow: hidden;
  border: 1px solid var(--border-light);
  background: var(--bg-primary);
}

.chat-left,
.chat-right {
  min-height: 0;
  overflow: hidden;
}

.chat-left {
  display: flex;
  flex-direction: column;
  border-right: 1px solid var(--border-light);
}

.chat-right {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.mention-help {
  position: sticky;
  top: 0;
  z-index: 5;
  border-left-color: var(--accent-sage);
  background: var(--bg-primary);
  box-shadow: 0 1px 0 var(--border-light);
}

.member-row {
  display: flex;
  gap: 4px;
  margin-top: 8px;
  max-height: 26px;
  overflow: hidden;
  flex-wrap: wrap;
}

.member-tag {
  font-size: 11px;
  padding: 1px 8px;
}

.member-more {
  font-size: 12px;
  color: var(--text-tertiary);
  line-height: 22px;
  white-space: nowrap;
}

@media (max-width: 980px) {
  .chat-shell {
    grid-template-columns: 1fr;
    height: auto;
    max-height: none;
  }

  .chat-left {
    max-height: 280px;
    border-right: none;
    border-bottom: 1px solid var(--border-light);
  }

  .chat-right {
    min-height: 520px;
  }
}
</style>
