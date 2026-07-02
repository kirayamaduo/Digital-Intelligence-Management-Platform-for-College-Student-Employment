<template>
  <div class="chat-page">
    <aside class="room-sidebar">
      <div class="profile-block">
        <h3>就业讨论群</h3>
        <p>相似经历的同学在这里交流</p>
        <div v-if="userProfile" class="profile-lines">
          <div v-if="userProfile.major">专业 · {{ userProfile.major }}</div>
          <div v-if="userProfile.target_city">城市 · {{ userProfile.target_city }}</div>
          <div v-if="userProfile.target_position">岗位 · {{ userProfile.target_position }}</div>
        </div>
      </div>

      <div class="room-list">
        <div v-for="room in rooms" :key="room.id"
          class="room-item"
          :class="{ active: currentRoom?.id === room.id }"
          @click="selectRoom(room)">
          <div class="room-row">
            <div>
              <div class="room-name">{{ room.name }}</div>
              <div class="room-meta">{{ room.member_count }} 人 · {{ room.tags?.slice(0, 2).join('、') || '' }}</div>
            </div>
            <button v-if="!isRoomJoined(room.id)" class="btn btn-sm join-btn" @click.stop="joinRoom(room)">加入</button>
          </div>
        </div>
      </div>

      <div v-if="recommendedRooms.length && showRecommendPanel" class="recommend-block">
        <div class="section-label recommend-label">
          <span>智能推荐</span>
          <button class="recommend-close" type="button" title="关闭智能推荐" @click="closeRecommendPanel">×</button>
        </div>
        <div v-for="room in recommendedRooms" :key="'rec-' + room.id" class="recommend-room" @click="selectRoom(room)">
          <div class="room-row">
            <div>
              <div class="recommend-name">{{ room.name }}</div>
              <div class="recommend-reason">{{ room.match_reason }}</div>
            </div>
            <button class="btn btn-sm btn-primary join-btn" @click.stop="joinRoom(room)">加入</button>
          </div>
        </div>
      </div>

      <div class="sidebar-actions">
        <button class="btn btn-sm" @click="showCreateRoom = true">+ 创建群</button>
        <button v-if="isAdmin" class="btn btn-sm" @click="showInviteUser = true">拉人</button>
      </div>
    </aside>

    <main class="chat-main">
      <template v-if="currentRoom">
        <header class="chat-header">
          <div class="room-row">
            <div>
              <h3>{{ currentRoom.name }}</h3>
              <p>{{ currentRoom.description }} · {{ roomMembers.length }} 位成员</p>
            </div>
            <button v-if="!isRoomJoined(currentRoom.id)" class="btn btn-sm btn-primary" @click="joinRoom(currentRoom)">加入群聊</button>
          </div>
          <div v-if="roomMembers.length" class="member-row">
            <span v-for="m in visibleRoomMembers" :key="m.id" class="tag member-tag">{{ m.nickname || m.username }}</span>
            <span v-if="hiddenMemberCount > 0" class="member-more">等 {{ hiddenMemberCount }} 位成员</span>
          </div>
        </header>

        <div ref="msgContainer" class="message-list">
          <div v-if="showMentionHint" class="mention-hint">
            <div class="mention-copy">
              <strong>@ 数字员工</strong>
              <span>可在群聊中一键召唤，绑定工作流的员工会直接执行对应流程。</span>
            </div>
            <div class="mention-chips">
              <button v-for="agent in mentionAgents" :key="agent.id" type="button"
                class="mention-chip"
                :class="{ workflow: isWorkflowAgent(agent) }"
                @click="insertMention(agent.name)">
                @{{ agent.name }}
                <small v-if="isWorkflowAgent(agent)">工作流</small>
              </button>
            </div>
            <button class="mention-close" type="button" title="关闭提示" @click="closeMentionHint">×</button>
          </div>

          <div v-for="msg in messages" :key="msg.client_id || msg.id"
            class="message-row"
            :class="{ mine: msg.user_id === currentUserId && !msg.is_agent && msg.user_id !== 0, system: msg.is_system }">
            <div v-if="!msg.is_system" class="message-author">
              <span v-if="msg.user_id === 0" class="system-author">AI</span>
              <span v-else>{{ msg.nickname || msg.username || '用户' }}</span>
              <span>{{ formatTime(msg.created_at) }}</span>
            </div>
            <div class="message-bubble" :class="{ agent: msg.is_agent || msg.user_id === 0, mine: msg.user_id === currentUserId }">
              {{ msg.content }}
            </div>
          </div>
          <div v-if="messages.length === 0" class="empty-chat">暂无消息，发送第一条消息吧</div>
        </div>

        <footer class="composer">
          <input ref="inputRef" v-model="newMessage" class="form-input" placeholder="输入消息..." @keyup.enter="sendMessage" />
          <button class="btn btn-primary" @click="sendMessage" :disabled="!wsConnected">
            {{ wsConnected ? '发送' : '连接中...' }}
          </button>
        </footer>
      </template>
      <template v-else>
        <div class="empty-room">选择一个讨论群组<br />或从左侧推荐快速加入</div>
      </template>
    </main>

    <div v-if="showCreateRoom" class="dialog-overlay" @click.self="showCreateRoom = false">
      <div class="card dialog-card">
        <div class="card-header">
          <span class="card-title">创建讨论群</span>
          <button class="btn btn-text" @click="showCreateRoom = false">关闭</button>
        </div>
        <form @submit.prevent="createRoom">
          <div class="form-group">
            <label class="form-label">群组名称</label>
            <input v-model="roomForm.name" class="form-input" required placeholder="例如：成都前端求职群" />
          </div>
          <div class="form-group">
            <label class="form-label">描述</label>
            <input v-model="roomForm.description" class="form-input" placeholder="群组简介..." />
          </div>
          <div class="form-group">
            <label class="form-label">标签（逗号分隔）</label>
            <input v-model="roomForm.tagsText" class="form-input" placeholder="成都, 前端, 2026届" />
          </div>
          <div class="dialog-actions">
            <button type="button" class="btn" @click="showCreateRoom = false">取消</button>
            <button type="submit" class="btn btn-primary">创建</button>
          </div>
        </form>
      </div>
    </div>

    <div v-if="showInviteUser" class="dialog-overlay" @click.self="showInviteUser = false">
      <div class="card dialog-card wide">
        <div class="card-header">
          <span class="card-title">邀请用户加入群组</span>
          <button class="btn btn-text" @click="showInviteUser = false">关闭</button>
        </div>
        <div v-if="!currentRoom" class="empty-dialog">请先选择一个群组</div>
        <div v-else>
          <p class="invite-copy">将用户添加到「{{ currentRoom.name }}」</p>
          <table class="data-table">
            <thead><tr><th>用户名</th><th>昵称</th><th>画像信息</th><th></th></tr></thead>
            <tbody>
              <tr v-for="u in allUsers" :key="u.id">
                <td>{{ u.username }}</td>
                <td>{{ u.nickname || '-' }}</td>
                <td class="muted">{{ [u.major, u.target_city].filter(Boolean).join(' · ') || '-' }}</td>
                <td>
                  <button v-if="!isRoomMember(u.id)" class="btn btn-sm" @click="inviteUser(u.id)">邀请</button>
                  <span v-else class="muted">已在群内</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted, nextTick, computed } from 'vue'
import api from '../../api'
import { useAuthStore } from '../../stores/auth'

const authStore = useAuthStore()
const rooms = ref<any[]>([])
const recommendedRooms = ref<any[]>([])
const showRecommendPanel = ref(localStorage.getItem('chatRecommendPanelClosed') !== '1')
function closeRecommendPanel() {
  showRecommendPanel.value = false
  localStorage.setItem('chatRecommendPanelClosed', '1')
}
const currentRoom = ref<any>(null)
const messages = ref<any[]>([])
const newMessage = ref('')
const msgContainer = ref<HTMLDivElement>()
const inputRef = ref<HTMLInputElement>()
const currentUserId = ref(0)
const roomMembers = ref<any[]>([])
const joinedRoomIds = ref<Set<number>>(new Set())
const allUsers = ref<any[]>([])
const userProfile = ref<any>(null)
const agents = ref<any[]>([])
const mentionHintClosedFor = ref(localStorage.getItem('chatMentionHintClosedFor') || '')

let ws: WebSocket | null = null
let agentsTimer: number | undefined
let localMessageSeq = 0
const wsConnected = ref(false)

const showCreateRoom = ref(false)
const roomForm = ref({ name: '', description: '', tagsText: '' })
const showInviteUser = ref(false)

const isAdmin = computed(() => authStore.isAdmin)
const myJoinedRoomIds = computed(() => new Set(rooms.value.filter(r => r.is_member).map(r => r.id)))
const mentionAgents = computed(() => agents.value.filter(a => a.status !== 'disabled'))
const mentionSignature = computed(() => mentionAgents.value.map(a => `${a.id}:${a.name}:${a.role_type}:${(a.skills || []).join(',')}`).sort().join('|'))
const showMentionHint = computed(() => mentionAgents.value.length > 0 && mentionHintClosedFor.value !== mentionSignature.value)
const visibleRoomMembers = computed(() => roomMembers.value.slice(0, 8))
const hiddenMemberCount = computed(() => Math.max(0, roomMembers.value.length - visibleRoomMembers.value.length))

function isWorkflowAgent(agent: any) {
  return agent.role_type === 'workflow_runner' || (agent.skills || []).some((skill: string) => skill.startsWith('run_workflow:'))
}

function closeMentionHint() {
  mentionHintClosedFor.value = mentionSignature.value
  localStorage.setItem('chatMentionHintClosedFor', mentionHintClosedFor.value)
}

function isRoomJoined(roomId: number) {
  return myJoinedRoomIds.value.has(roomId) || joinedRoomIds.value.has(roomId)
}

async function fetchAgents() {
  try {
    const res: any = await api.get('/api/v1/agents')
    agents.value = res.data || []
  } catch {
    agents.value = []
  }
}

function insertMention(name: string) {
  newMessage.value = `@${name} `
  nextTick(() => inputRef.value?.focus())
}

async function fetchRooms() {
  try {
    const res: any = await api.get('/api/v1/chat/rooms')
    rooms.value = res.data || []
  } catch {
    rooms.value = []
  }
}

async function fetchRecommended() {
  try {
    const res: any = await api.get('/api/v1/chat/recommended')
    recommendedRooms.value = res.data || []
  } catch {
    recommendedRooms.value = []
  }
}

async function fetchUserProfile() {
  try {
    const res: any = await api.get('/api/v1/auth/me')
    userProfile.value = res.data
    if (res.data?.id) currentUserId.value = res.data.id
  } catch {}
}

async function fetchAllUsers() {
  try {
    const res: any = await api.get('/api/v1/users')
    allUsers.value = res.data?.items || []
  } catch {
    allUsers.value = []
  }
}

function isRoomMember(userId: number) {
  return roomMembers.value.some((m: any) => m.id === userId)
}

function messageTimeValue(msg: any) {
  const parsed = msg.created_at ? Date.parse(msg.created_at) : NaN
  return Number.isNaN(parsed) ? 0 : parsed
}

function nextLocalId(prefix = 'local') {
  localMessageSeq += 1
  return `${prefix}-${Date.now()}-${localMessageSeq}`
}

function sortMessages() {
  messages.value.sort((a: any, b: any) => {
    const aOrder = Number(a.display_order ?? a.id) || 0
    const bOrder = Number(b.display_order ?? b.id) || 0
    if (aOrder && bOrder && aOrder !== bOrder) return aOrder - bOrder
    const byTime = messageTimeValue(a) - messageTimeValue(b)
    if (byTime !== 0) return byTime
    return (Number(a.id) || 0) - (Number(b.id) || 0)
  })
}

function scrollToBottom() {
  nextTick(() => {
    if (msgContainer.value) msgContainer.value.scrollTop = msgContainer.value.scrollHeight
  })
}

function upsertMessage(message: any) {
  const idxByClient = message.client_id
    ? messages.value.findIndex((m: any) => m.client_id === message.client_id)
    : -1
  const idxById = message.id ? messages.value.findIndex((m: any) => m.id === message.id) : -1
  const idxByOptimistic = message.user_id === currentUserId.value
    ? messages.value.findIndex((m: any) => m._optimistic && m.content === message.content)
    : -1
  const idx = idxByClient >= 0 ? idxByClient : idxById >= 0 ? idxById : idxByOptimistic
  if (idx >= 0) {
    messages.value[idx] = {
      ...messages.value[idx],
      ...message,
      display_order: message.display_order ?? messages.value[idx].display_order ?? message.id,
      _optimistic: false,
    }
  } else {
    messages.value.push({
      ...message,
      display_order: message.display_order ?? message.id ?? Date.now(),
    })
  }
  sortMessages()
  scrollToBottom()
}

async function joinRoom(room: any) {
  try {
    await api.post(`/api/v1/chat/rooms/${room.id}/join`)
    joinedRoomIds.value.add(room.id)
    if (currentRoom.value?.id === room.id) fetchRoomDetail(room.id)
    fetchRooms()
    fetchRecommended()
  } catch {}
}

async function inviteUser(userId: number) {
  if (!currentRoom.value) return
  try {
    await api.post(`/api/v1/chat/rooms/${currentRoom.value.id}/join`, {}, { params: { user_id: userId } })
    fetchRoomDetail(currentRoom.value.id)
  } catch {}
}

async function selectRoom(room: any) {
  currentRoom.value = room
  await fetchAgents()
  messages.value = []
  roomMembers.value = []
  if (ws) {
    ws.close()
    ws = null
  }
  await fetchRoomDetail(room.id)
  if (!isRoomJoined(room.id)) return
  try {
    const res: any = await api.get(`/api/v1/chat/rooms/${room.id}/messages`, { params: { page: 1, page_size: 50 } })
    messages.value = res.data?.items || []
    sortMessages()
  } catch {}
  connectWS(room.id)
  await nextTick()
  scrollToBottom()
}

async function fetchRoomDetail(roomId: number) {
  try {
    const res: any = await api.get(`/api/v1/chat/rooms/${roomId}`)
    if (res.data) {
      roomMembers.value = res.data.members || []
      if (res.data.is_member !== false) joinedRoomIds.value.add(roomId)
    }
  } catch {}
}

function connectWS(roomId: number) {
  const token = localStorage.getItem('access_token')
  if (!token) return
  const userId = authStore.user?.id || userProfile.value?.id || currentUserId.value
  currentUserId.value = userId
  if (ws) {
    ws.close()
    ws = null
  }
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  ws = new WebSocket(`${protocol}//${window.location.host}/ws/chat/${roomId}?token=${encodeURIComponent(token)}`)
  ws.onopen = () => {
    wsConnected.value = true
    ws?.send(JSON.stringify({ type: 'auth', token }))
  }
  ws.onmessage = (event) => {
    const data = JSON.parse(event.data)
    if (data.type === 'message') {
      upsertMessage({
        id: data.id || nextLocalId('server'),
        client_id: data.client_id,
        room_id: roomId,
        user_id: data.user_id,
        username: data.username,
        content: data.content,
        created_at: data.timestamp,
        display_order: data.display_order ?? data.id,
      })
    } else if (data.type === 'agent_reply_start') {
      upsertMessage({
        id: data.client_id || nextLocalId('agent'),
        client_id: data.client_id,
        room_id: roomId,
        user_id: -Number(data.agent_id || 0),
        username: data.agent_name,
        content: data.content || '正在处理...',
        created_at: data.timestamp,
        display_order: data.display_order ?? Date.now(),
        is_agent: true,
        agent_name: data.agent_name,
        _streaming: true,
      })
    } else if (data.type === 'agent_reply_delta') {
      const idx = data.client_id
        ? messages.value.findIndex((m: any) => m.client_id === data.client_id)
        : -1
      if (idx >= 0) {
        const current = messages.value[idx]
        const baseContent = current.content === '正在处理...' ? '' : current.content || ''
        messages.value[idx] = {
          ...current,
          content: baseContent + (data.delta || ''),
          created_at: data.timestamp || current.created_at,
          display_order: data.display_order ?? current.display_order,
          _streaming: true,
        }
        sortMessages()
        scrollToBottom()
      } else {
        upsertMessage({
          id: data.client_id || nextLocalId('agent'),
          client_id: data.client_id,
          room_id: roomId,
          user_id: -Number(data.agent_id || 0),
          username: data.agent_name,
          content: data.delta || '',
          created_at: data.timestamp,
          display_order: data.display_order ?? Date.now(),
          is_agent: true,
          agent_name: data.agent_name,
          _streaming: true,
        })
      }
    } else if (data.type === 'agent_reply_done') {
      upsertMessage({
        id: data.id || data.client_id || nextLocalId('agent'),
        client_id: data.client_id,
        room_id: roomId,
        user_id: -Number(data.agent_id || 0),
        username: data.agent_name,
        content: data.content || '',
        created_at: data.timestamp,
        display_order: data.display_order ?? data.id,
        is_agent: true,
        agent_name: data.agent_name,
        _streaming: false,
      })
    } else if (data.type === 'agent_reply') {
      upsertMessage({
        id: data.id || nextLocalId('agent'),
        client_id: data.client_id,
        room_id: roomId,
        user_id: -data.agent_id,
        username: data.agent_name,
        content: data.content,
        created_at: data.timestamp,
        display_order: data.display_order ?? data.id,
        is_agent: true,
        agent_name: data.agent_name,
      })
    } else if (data.type === 'system') {
      upsertMessage({
        id: data.id || nextLocalId('system'),
        room_id: roomId,
        user_id: 0,
        username: '系统',
        content: data.content,
        created_at: data.timestamp,
        display_order: data.display_order ?? Date.now(),
        is_system: true,
      })
    } else if (data.type === 'error') {
      upsertMessage({
        id: nextLocalId('error'),
        room_id: roomId,
        user_id: 0,
        username: '系统',
        content: data.message || '消息发送失败',
        created_at: new Date().toISOString(),
        display_order: Date.now(),
        is_system: true,
      })
    }
  }
  ws.onclose = () => {
    wsConnected.value = false
    ws = null
  }
  ws.onerror = () => {
    wsConnected.value = false
  }
}

function sendMessage() {
  if (!newMessage.value.trim() || !ws || !wsConnected.value) return
  const content = newMessage.value
  const clientId = nextLocalId('msg')
  messages.value.push({
    id: clientId,
    client_id: clientId,
    user_id: currentUserId.value,
    username: authStore.user?.username || '我',
    content,
    created_at: new Date().toISOString(),
    display_order: Date.now(),
    _optimistic: true,
  })
  ws.send(JSON.stringify({ type: 'message', content, client_id: clientId }))
  newMessage.value = ''
  scrollToBottom()
}

async function createRoom() {
  try {
    const tags = roomForm.value.tagsText ? roomForm.value.tagsText.split(',').map((s: string) => s.trim()).filter(Boolean) : []
    await api.post('/api/v1/chat/rooms', {
      name: roomForm.value.name,
      description: roomForm.value.description,
      tags,
    })
    showCreateRoom.value = false
    roomForm.value = { name: '', description: '', tagsText: '' }
    fetchRooms()
  } catch {}
}

function formatTime(t: string) {
  if (!t) return ''
  const d = new Date(t)
  if (Number.isNaN(d.getTime())) return t.slice(11, 19)
  return d.toLocaleTimeString('zh-CN', {
    timeZone: 'Asia/Shanghai',
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

onMounted(() => {
  fetchRooms()
  fetchRecommended()
  fetchUserProfile()
  fetchAllUsers()
  fetchAgents()
  agentsTimer = window.setInterval(fetchAgents, 10000)
  if (authStore.user?.id) currentUserId.value = authStore.user.id
})

onUnmounted(() => {
  if (ws) ws.close()
  if (agentsTimer) window.clearInterval(agentsTimer)
})
</script>

<style scoped>
.chat-page {
  display: grid;
  grid-template-columns: 300px 1fr;
  border: 1px solid var(--border-color);
  height: clamp(560px, calc(100vh - 180px), 820px);
  min-height: 0;
  overflow: hidden;
}
.room-sidebar {
  border-right: 1px solid var(--border-light);
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}
.profile-block {
  padding: 16px;
  border-bottom: 1px solid var(--border-light);
}
.profile-block h3, .chat-header h3 {
  margin: 0;
  font-size: 15px;
  letter-spacing: 0.04em;
}
.profile-block p, .chat-header p {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--text-tertiary);
}
.profile-lines {
  margin-top: 8px;
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.6;
  font-family: var(--font-sans);
}
.room-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}
.room-item {
  padding: 12px 16px;
  cursor: pointer;
  border-bottom: 1px solid var(--border-light);
  transition: background 0.15s;
}
.room-item:hover, .room-item.active { background: var(--bg-secondary); }
.room-item.active { border-left: 2px solid var(--accent-vermilion); }
.room-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
.room-name {
  font-size: 14px;
  font-weight: 600;
}
.room-meta, .recommend-reason {
  font-size: 12px;
  color: var(--text-tertiary);
  margin-top: 2px;
}
.recommend-block {
  border-top: 1px solid var(--border-light);
  padding: 12px 16px;
  background: var(--bg-secondary);
  flex: 0 0 auto;
  max-height: 180px;
  overflow-y: auto;
}
.section-label {
  font-size: 12px;
  color: var(--text-tertiary);
  letter-spacing: 0.05em;
  margin-bottom: 8px;
}
.recommend-label {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.recommend-close {
  border: none;
  background: transparent;
  color: var(--text-tertiary);
  font-size: 16px;
  line-height: 1;
  cursor: pointer;
  padding: 0 2px;
}
.recommend-close:hover {
  color: var(--text-secondary);
}
.recommend-room {
  padding: 8px 4px;
  cursor: pointer;
  border-bottom: 1px solid var(--border-light);
}
.recommend-name {
  font-size: 13px;
  font-weight: 600;
}
.join-btn {
  font-size: 11px;
  padding: 2px 10px;
}
.sidebar-actions {
  padding: 12px 16px;
  border-top: 1px solid var(--border-light);
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}
.chat-main {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  overflow: hidden;
}
.chat-header {
  padding: 16px 24px;
  border-bottom: 1px solid var(--border-light);
}
.member-row {
  margin-top: 8px;
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
  max-height: 26px;
  overflow: hidden;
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
.message-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 16px 24px;
}
.mention-hint {
  position: sticky;
  top: 0;
  z-index: 5;
  display: grid;
  grid-template-columns: minmax(160px, 260px) 1fr auto;
  align-items: center;
  gap: 12px;
  margin-bottom: 14px;
  padding: 10px 12px;
  border: 1px solid var(--border-light);
  background: var(--bg-secondary);
  box-shadow: 0 1px 0 var(--border-light);
}
.mention-copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 12px;
  color: var(--text-tertiary);
}
.mention-copy strong {
  color: var(--text-primary);
  font-size: 13px;
}
.mention-chips {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.mention-chip {
  border: 1px solid var(--border-color);
  background: var(--bg-primary);
  color: var(--text-secondary);
  padding: 4px 8px;
  font-size: 12px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.mention-chip.workflow {
  border-color: var(--accent-sage);
}
.mention-chip small {
  color: var(--accent-sage);
  font-size: 10px;
}
.mention-close {
  border: 0;
  background: transparent;
  color: var(--text-tertiary);
  cursor: pointer;
  font-size: 18px;
  line-height: 1;
}
.message-row {
  margin-bottom: 16px;
  text-align: left;
}
.message-row.mine { text-align: right; }
.message-row.system {
  text-align: center;
  margin: 10px 0 14px;
}
.message-author {
  font-size: 12px;
  color: var(--text-tertiary);
  margin-bottom: 4px;
  font-family: var(--font-sans);
  display: flex;
  gap: 8px;
}
.message-row.mine .message-author { justify-content: flex-end; }
.system-author {
  color: var(--accent-sage);
  font-weight: 600;
}
.message-bubble {
  display: inline-block;
  padding: 10px 16px;
  font-size: 14px;
  line-height: 1.7;
  max-width: 75%;
  font-family: var(--font-sans);
  white-space: pre-wrap;
  background: var(--bg-secondary);
}
.message-row.system .message-bubble {
  max-width: min(70%, 520px);
  padding: 5px 12px;
  border: 1px solid var(--border-light);
  background: var(--bg-primary);
  color: var(--text-tertiary);
  font-size: 12px;
  line-height: 1.5;
}
.message-bubble.mine {
  background: var(--bg-tertiary);
}
.message-bubble.agent {
  background: var(--bg-primary);
  border: 1px solid var(--accent-sage);
  border-left: 3px solid var(--accent-sage);
}
.empty-chat, .empty-room, .empty-dialog {
  text-align: center;
  color: var(--text-tertiary);
  font-size: 14px;
}
.empty-chat { padding: 80px 0; }
.empty-room {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  line-height: 1.8;
}
.composer {
  padding: 12px 24px;
  border-top: 1px solid var(--border-light);
  display: flex;
  gap: 8px;
  align-items: center;
}
.composer .form-input { flex: 1; }
.dialog-card {
  width: min(420px, calc(100vw - 32px));
  margin: auto;
  position: relative;
  top: 50%;
  transform: translateY(-50%);
}
.dialog-card.wide {
  width: min(620px, calc(100vw - 32px));
  max-height: 80vh;
  overflow-y: auto;
}
.dialog-actions {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}
.invite-copy {
  font-size: 13px;
  color: var(--text-secondary);
  margin-bottom: 12px;
}
.muted {
  font-size: 12px;
  color: var(--text-tertiary);
}
@media (max-width: 900px) {
  .chat-page {
    grid-template-columns: 1fr;
    height: calc(100vh - 150px);
    min-height: 620px;
  }
  .room-sidebar {
    min-height: 0;
    max-height: 240px;
    border-right: 0;
    border-bottom: 1px solid var(--border-light);
  }
  .mention-hint { grid-template-columns: 1fr auto; }
  .mention-chips { grid-column: 1 / -1; }
}
</style>
