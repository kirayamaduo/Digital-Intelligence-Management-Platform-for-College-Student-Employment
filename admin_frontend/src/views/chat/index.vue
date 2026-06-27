<template>
  <div class="chat-page" style="display:grid;grid-template-columns:300px 1fr;gap:0;border:1px solid var(--border-color);">
    <!-- 左侧面板 -->
    <div style="border-right:1px solid var(--border-light);display:flex;flex-direction:column;">
      <!-- 用户画像 -->
      <div style="padding:16px;border-bottom:1px solid var(--border-light);">
        <h3 style="font-size:15px;letter-spacing:0.08em;margin:0;">就业讨论群</h3>
        <p style="font-size:12px;color:var(--text-tertiary);margin-top:4px;">相似经历的同学在这里交流</p>
        <div v-if="userProfile" style="margin-top:8px;font-size:12px;color:var(--text-secondary);line-height:1.6;font-family:var(--font-sans);">
          <div v-if="userProfile.major">专业 · {{ userProfile.major }}</div>
          <div v-if="userProfile.target_city">城市 · {{ userProfile.target_city }}</div>
          <div v-if="userProfile.target_position">岗位 · {{ userProfile.target_position }}</div>
        </div>
      </div>
      
      <!-- 房间列表 -->
      <div style="flex:1;overflow-y:auto;">
        <div v-for="room in rooms" :key="room.id" 
          class="room-item"
          :class="{ active: currentRoom?.id === room.id }"
          @click="selectRoom(room)">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <div>
              <div style="font-size:14px;font-weight:600;">{{ room.name }}</div>
              <div style="font-size:12px;color:var(--text-tertiary);margin-top:2px;">
                {{ room.member_count }} 人 · {{ room.tags?.slice(0,2).join('、') || '' }}
              </div>
            </div>
            <button v-if="!isRoomJoined(room.id)" class="btn btn-sm" style="font-size:11px;padding:2px 10px;" @click.stop="joinRoom(room)">加入</button>
          </div>
        </div>
      </div>
      
      <!-- 推荐群组 -->
      <div v-if="recommendedRooms.length" style="border-top:1px solid var(--border-light);padding:12px 16px;background:var(--bg-secondary);">
        <div style="font-size:12px;color:var(--text-tertiary);letter-spacing:0.05em;margin-bottom:8px;">智能推荐</div>
        <div v-for="room in recommendedRooms" :key="'rec-'+room.id" 
          style="padding:8px 4px;cursor:pointer;border-bottom:1px solid var(--border-light);"
          @click="selectRoom(room)">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <div>
              <div style="font-size:13px;font-weight:600;">{{ room.name }}</div>
              <div style="font-size:11px;color:var(--text-tertiary);margin-top:2px;">{{ room.match_reason }}</div>
            </div>
            <button class="btn btn-sm btn-primary" style="font-size:11px;padding:2px 10px;" @click.stop="joinRoom(room)">加入</button>
          </div>
        </div>
      </div>
      
      <!-- 底部按钮 -->
      <div style="padding:12px 16px;border-top:1px solid var(--border-light);display:flex;gap:8px;">
        <button class="btn btn-sm" style="flex:1;justify-content:center;" @click="showCreateRoom = true">+ 创建群</button>
        <button v-if="isAdmin" class="btn btn-sm" style="flex:1;justify-content:center;" @click="showInviteUser = true">拉人</button>
      </div>
    </div>

    <!-- 右侧聊天区 -->
    <div style="display:flex;flex-direction:column;height:600px;">
      <template v-if="currentRoom">
        <div style="padding:16px 24px;border-bottom:1px solid var(--border-light);">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <div>
              <h3 style="font-size:16px;letter-spacing:0.05em;margin:0;">{{ currentRoom.name }}</h3>
              <p style="font-size:12px;color:var(--text-tertiary);margin-top:4px;">
                {{ currentRoom.description }} · {{ roomMembers.length }} 位成员
              </p>
            </div>
            <button v-if="!isRoomJoined(currentRoom.id)" class="btn btn-sm btn-primary" @click="joinRoom(currentRoom)">加入群聊</button>
          </div>
          <!-- 成员列表 -->
          <div v-if="roomMembers.length" style="margin-top:8px;display:flex;gap:4px;flex-wrap:wrap;">
            <span v-for="m in roomMembers" :key="m.id" class="tag" style="font-size:11px;padding:1px 8px;">
              {{ m.nickname || m.username }}
            </span>
          </div>
        </div>
        
        <div ref="msgContainer" style="flex:1;overflow-y:auto;padding:16px 24px;">
          <!-- @机器人 快捷提示 -->
          <div v-if="agents.length" style="margin-bottom:12px;padding:8px 12px;background:var(--bg-secondary);font-size:12px;color:var(--text-tertiary);line-height:1.8;border:1px solid var(--border-light);">
            在消息中输入 <code style="background:var(--bg-tertiary);padding:1px 4px;">@机器人名 问题</code> 可召唤AI助手：
            <span v-for="a in agents" :key="a.id" class="tag" style="margin:2px;cursor:pointer;" @click="insertMention(a.name)">@{{ a.name }}</span>
          </div>
          <div v-for="msg in messages" :key="msg.id" 
            style="margin-bottom:16px;"
            :style="{textAlign: msg.user_id === currentUserId && !msg.is_agent && msg.user_id !== 0 ? 'right' : 'left'}">
            <div style="font-size:12px;color:var(--text-tertiary);margin-bottom:4px;font-family:var(--font-sans);">
              <span v-if="msg.user_id === 0" style="color:var(--accent-sage);font-weight:600;">AI</span>
              <span v-else>{{ msg.nickname || msg.username || '用户' }}</span>
              <span style="margin-left:8px;">{{ formatTime(msg.created_at) }}</span>
            </div>
            <div style="display:inline-block;padding:10px 16px;font-size:14px;line-height:1.7;max-width:75%;font-family:var(--font-sans);white-space:pre-wrap;"
              :style="{
                background: msg.is_agent || msg.user_id === 0 ? 'var(--bg-primary)' : msg.user_id === currentUserId ? 'var(--bg-tertiary)' : 'var(--bg-secondary)',
                border: msg.is_agent || msg.user_id === 0 ? '1px solid var(--accent-sage)' : 'none',
                borderLeft: msg.is_agent || msg.user_id === 0 ? '3px solid var(--accent-sage)' : 'none',
              }">
              {{ msg.content }}
            </div>
          </div>
          <div v-if="messages.length === 0" style="text-align:center;color:var(--text-tertiary);padding:80px 0;font-size:14px;">
            暂无消息，发送第一条消息吧
          </div>
        </div>
        
        <div style="padding:12px 24px;border-top:1px solid var(--border-light);display:flex;gap:8px;align-items:center;">
          <input v-model="newMessage" class="form-input" placeholder="输入消息..." 
            @keyup.enter="sendMessage" style="flex:1;" />
          <button class="btn btn-primary" @click="sendMessage" :disabled="!wsConnected">
            {{ wsConnected ? '发送' : '连接中...' }}
          </button>
        </div>
      </template>
      <template v-else>
        <div style="flex:1;display:flex;align-items:center;justify-content:center;color:var(--text-tertiary);font-size:15px;letter-spacing:0.05em;">
          选择一个讨论群组<br>或点击左侧「推荐」快速加入
        </div>
      </template>
    </div>

    <!-- 创建房间对话框 -->
    <div v-if="showCreateRoom" class="dialog-overlay" @click.self="showCreateRoom = false">
      <div class="card" style="width:400px;margin:auto;position:relative;top:50%;transform:translateY(-50%);">
        <div class="card-header">
          <span class="card-title">创建讨论群</span>
          <button class="btn btn-text" @click="showCreateRoom = false">关闭</button>
        </div>
        <form @submit.prevent="createRoom">
          <div class="form-group">
            <label class="form-label">群组名称</label>
            <input v-model="roomForm.name" class="form-input" required placeholder="如：成都前端求职群" />
          </div>
          <div class="form-group">
            <label class="form-label">描述</label>
            <input v-model="roomForm.description" class="form-input" placeholder="群组简介..." />
          </div>
          <div class="form-group">
            <label class="form-label">标签（逗号分隔）</label>
            <input v-model="roomForm.tagsText" class="form-input" placeholder="成都, 前端, 2025届" />
          </div>
          <div style="display:flex;gap:12px;justify-content:flex-end;">
            <button type="button" class="btn" @click="showCreateRoom = false">取消</button>
            <button type="submit" class="btn btn-primary">创建</button>
          </div>
        </form>
      </div>
    </div>

    <!-- 拉人对话框 -->
    <div v-if="showInviteUser" class="dialog-overlay" @click.self="showInviteUser = false">
      <div class="card" style="width:480px;margin:auto;position:relative;top:50%;transform:translateY(-50%);max-height:80vh;overflow-y:auto;">
        <div class="card-header">
          <span class="card-title">邀请用户加入群组</span>
          <button class="btn btn-text" @click="showInviteUser = false">关闭</button>
        </div>
        <div v-if="!currentRoom" style="text-align:center;padding:32px;color:var(--text-tertiary);">请先选择一个群组</div>
        <div v-else>
          <p style="font-size:13px;color:var(--text-secondary);margin-bottom:12px;">
            将用户添加到「{{ currentRoom.name }}」
          </p>
          <table class="data-table">
            <thead><tr><th>用户名</th><th>昵称</th><th>头像信息</th><th></th></tr></thead>
            <tbody>
              <tr v-for="u in allUsers" :key="u.id">
                <td>{{ u.username }}</td>
                <td>{{ u.nickname || '-' }}</td>
                <td style="font-size:12px;color:var(--text-tertiary);">{{ [u.major, u.target_city].filter(Boolean).join(' · ') || '-' }}</td>
                <td>
                  <button v-if="!isRoomMember(u.id)" class="btn btn-sm" @click="inviteUser(u.id)">邀请</button>
                  <span v-else style="font-size:12px;color:var(--text-tertiary);">已在群</span>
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
const currentRoom = ref<any>(null)
const messages = ref<any[]>([])
const newMessage = ref('')
const msgContainer = ref<HTMLDivElement>()
const currentUserId = ref(0)
const roomMembers = ref<any[]>([])
const joinedRoomIds = ref<Set<number>>(new Set())
const allUsers = ref<any[]>([])
const userProfile = ref<any>(null)

let ws: WebSocket | null = null
const wsConnected = ref(false)

const showCreateRoom = ref(false)
const roomForm = ref({ name: '', description: '', tagsText: '' })
const showInviteUser = ref(false)
const agents = ref<any[]>([])

const isAdmin = computed(() => authStore.isAdmin)

// 当前用户的已加入房间ID集合（从 API 返回的 is_member 构建）
const myJoinedRoomIds = computed(() => new Set(
  rooms.value.filter(r => r.is_member).map(r => r.id)
))

function isRoomJoined(roomId: number) {
  return myJoinedRoomIds.value.has(roomId) || joinedRoomIds.value.has(roomId)
}

async function fetchAgents() {
  try {
    const res: any = await api.get('/api/v1/agents')
    agents.value = res.data || []
  } catch { agents.value = [] }
}

function insertMention(name: string) {
  newMessage.value = `@${name} `
  const input = document.querySelector<HTMLInputElement>('.chat-page input')
  input?.focus()
}

async function fetchRooms() {
  try {
    const res: any = await api.get('/api/v1/chat/rooms')
    rooms.value = res.data || []
  } catch { rooms.value = [] }
}

async function fetchRecommended() {
  try {
    const res: any = await api.get('/api/v1/chat/recommended')
    recommendedRooms.value = res.data || []
  } catch { recommendedRooms.value = [] }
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
  } catch { allUsers.value = [] }
}

function isRoomMember(userId: number) {
  return roomMembers.value.some((m: any) => m.id === userId)
}

function messageTimeValue(msg: any) {
  const parsed = msg.created_at ? Date.parse(msg.created_at) : NaN
  return Number.isNaN(parsed) ? 0 : parsed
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
  const idxById = message.id ? messages.value.findIndex((m: any) => m.id === message.id) : -1
  const idxByOptimistic = message.user_id === currentUserId.value
    ? messages.value.findIndex((m: any) => m._optimistic && m.content === message.content)
    : -1
  const idx = idxById >= 0 ? idxById : idxByOptimistic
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
    // Refresh room members
    if (currentRoom.value?.id === room.id) {
      fetchRoomDetail(room.id)
    }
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
  messages.value = []
  roomMembers.value = []
  
  if (ws) { ws.close(); ws = null }
  
  // Fetch room detail (with members)
  await fetchRoomDetail(room.id)
  if (!isRoomJoined(room.id)) {
    return
  }
  
  // Fetch message history
  try {
    const res: any = await api.get(`/api/v1/chat/rooms/${room.id}/messages`, { params: { page: 1, page_size: 50 } })
    messages.value = res.data?.items || []
    sortMessages()
  } catch {}
  
  // Connect WebSocket
  connectWS(room.id)
  
  await nextTick()
  if (msgContainer.value) msgContainer.value.scrollTop = msgContainer.value.scrollHeight
}

async function fetchRoomDetail(roomId: number) {
  try {
    const res: any = await api.get(`/api/v1/chat/rooms/${roomId}`)
    if (res.data) {
      roomMembers.value = res.data.members || []
      if (res.data.is_member !== false) {
        joinedRoomIds.value.add(roomId)
      }
    }
  } catch {}
}

function connectWS(roomId: number) {
  const token = localStorage.getItem('access_token')
  if (!token) return

  const userId = authStore.user?.id || userProfile.value?.id || currentUserId.value
  currentUserId.value = userId
  
  if (ws) { ws.close(); ws = null }
  
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  const host = window.location.host
  ws = new WebSocket(`${protocol}//${host}/ws/chat/${roomId}?token=${encodeURIComponent(token)}`)
  
  ws.onopen = () => {
    wsConnected.value = true
    ws?.send(JSON.stringify({ type: 'auth', token }))
  }
  
  ws.onmessage = (event) => {
    const data = JSON.parse(event.data)
    if (data.type === 'message') {
      upsertMessage({
        id: data.id || Date.now(),
        room_id: roomId,
        user_id: data.user_id,
        username: data.username,
        content: data.content,
        created_at: data.timestamp,
        display_order: data.display_order ?? data.id,
      })
    } else if (data.type === 'agent_reply') {
      // AI机器人回复
      upsertMessage({
        id: data.id || Date.now(),
        room_id: roomId,
        user_id: -data.agent_id, // 负ID表示机器人
        username: data.agent_name,
        content: data.content,
        created_at: data.timestamp,
        display_order: data.display_order ?? data.id,
        is_agent: true,
        agent_name: data.agent_name,
      })
    } else if (data.type === 'system') {
      upsertMessage({
        id: Date.now(),
        room_id: roomId,
        user_id: 0,
        username: '系统',
        content: data.content,
        created_at: data.timestamp,
      })
    } else if (data.type === 'error') {
      upsertMessage({
        id: Date.now(),
        room_id: roomId,
        user_id: 0,
        username: '系统',
        content: data.message || '消息发送失败',
        created_at: new Date().toISOString(),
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
  // 乐观渲染：立即显示用户消息，不必等WS广播回来
  messages.value.push({
    id: Date.now(),
    user_id: currentUserId.value,
    username: authStore.user?.username || '我',
    content: content,
    created_at: new Date().toISOString(),
    display_order: Date.now(),
    _optimistic: true,
  })
  ws.send(JSON.stringify({ type: 'message', content }))
  newMessage.value = ''
  nextTick(() => { if (msgContainer.value) msgContainer.value.scrollTop = msgContainer.value.scrollHeight })
}

async function createRoom() {
  try {
    const tags = roomForm.value.tagsText ? roomForm.value.tagsText.split(',').map((s: string) => s.trim()) : []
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
  if (authStore.user?.id) currentUserId.value = authStore.user.id
})

onUnmounted(() => { if (ws) ws.close() })
</script>

<style scoped>
.room-item {
  padding: 12px 16px;
  cursor: pointer;
  border-bottom: 1px solid var(--border-light);
  transition: background 0.15s;
}
.room-item:hover { background: var(--bg-secondary); }
.room-item.active { background: var(--bg-secondary); border-left: 2px solid var(--accent-vermilion); }
</style>
