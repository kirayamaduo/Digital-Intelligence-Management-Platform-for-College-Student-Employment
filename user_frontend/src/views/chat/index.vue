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
          <div class="row" style="flex-wrap:nowrap;gap:10px;">
            <UserAvatar :src="c.peer_avatar" :name="c.peer_name" :size="32" />
            <div style="flex:1;min-width:0;">
              <div style="font-size:14px;font-weight:600;">{{ c.peer_name }}</div>
              <div class="muted" style="font-size:12px;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{{ c.last_message || '开始聊天' }}</div>
            </div>
          </div>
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
          <template v-for="m in messages" :key="m.client_id || m.id">
            <div v-if="m.is_recalled" class="msg-recalled-row">{{ recalledText(m) }}</div>
            <div v-else class="msg-row" :class="{ me: isMe(m) }">
              <UserAvatar v-if="m.user_id !== 0" :src="m.avatar" :name="m.nickname || m.username || '用户'" :size="32" />
              <div v-else class="ai-avatar-badge">AI</div>
              <div class="msg-col">
                <div class="msg-meta">
                  <span v-if="m.user_id === 0" style="color:var(--accent-sage);font-weight:600;">{{ m.nickname || m.username || 'AI' }}</span>
                  <span v-else>{{ m.nickname || m.username || '用户' }}</span>
                  <span style="margin-left:8px;">{{ formatTime(m.created_at) }}</span>
                </div>
                <div class="msg-bubble-wrap">
                  <div class="msg-bubble" :class="m.user_id === 0 ? 'agent' : (isMe(m) ? 'me' : 'them')">
                    <div v-if="m.quote" class="msg-quote"><span class="msg-quote-name">{{ m.quote.nickname || '对方' }}</span>：{{ m.quote.content }}</div>
                    <div v-if="m.user_id === 0" class="ai-markdown" v-html="renderAi(m.content)"></div>
                    <img v-else-if="m.message_type === 'image' && m.attachment_url" :src="m.attachment_url" class="msg-image" @click="openImagePreview(m.attachment_url)" />
                    <a v-else-if="m.message_type === 'file' && m.attachment_url" :href="m.attachment_url" target="_blank" rel="noopener" download class="msg-file">
                      <span class="msg-file-icon">
                        <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M14 3v5h5"/><path d="M6 3h8l5 5v11a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/></svg>
                      </span>
                      <span class="msg-file-info">
                        <span class="msg-file-name">{{ m.attachment_name || m.content || '文件' }}</span>
                        <span class="msg-file-size">{{ formatFileSize(m.attachment_size) }} · 点击下载</span>
                      </span>
                    </a>
                    <template v-else>{{ m.content }}</template>
                  </div>
                  <div class="msg-actions">
                    <button class="msg-action-btn" @click="startQuote(m)">引用</button>
                    <button v-if="isMe(m)" class="msg-action-btn" @click="recallMessage(m)">撤回</button>
                  </div>
                </div>
              </div>
            </div>
          </template>
        </div>

        <div v-if="quoting" class="quote-bar">
          <div class="quote-bar-text"><strong>{{ quoting.nickname }}</strong>：{{ quoting.content }}</div>
          <button class="quote-bar-close" @click="cancelQuote" aria-label="取消引用">✕</button>
        </div>
        <p v-if="uploadError" style="color:var(--danger);font-size:12px;padding:0 24px;margin:6px 0 0;">{{ uploadError }}</p>
        <p v-if="moderationNotice" class="moderation-notice">
          ⚠️ {{ moderationNotice }}
        </p>
        <div v-if="pendingImages.length" class="pending-strip">
          <div v-for="img in pendingImages" :key="img.id" class="pending-thumb">
            <img :src="img.previewUrl" alt="待发送图片" />
            <span v-if="img.status === 'uploading'" class="pending-mask">上传中…</span>
            <span v-else-if="img.status === 'error'" class="pending-mask pending-mask-error">失败</span>
            <button class="pending-remove" type="button" title="移除" @click="removePending(img.id)">✕</button>
          </div>
        </div>
        <div style="padding:12px 24px;border-top:1px solid var(--border-light);position:relative;" class="row">
          <div v-if="showEmoji" ref="emojiPanel" class="emoji-panel">
            <div v-for="(group, gi) in emojiGroups" :key="gi" class="emoji-group">
              <div class="emoji-group-title">{{ group.name }}</div>
              <div class="emoji-grid">
                <button v-for="e in group.list" :key="e" type="button" class="emoji-item" @click="insertEmoji(e)">{{ e }}</button>
              </div>
            </div>
          </div>
          <button class="btn btn-icon" type="button" title="表情" :disabled="!wsConnected" @click.stop="showEmoji = !showEmoji">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M8.5 14.5a4 4 0 0 0 7 0"/><circle cx="9" cy="9.5" r="0.6" fill="currentColor"/><circle cx="15" cy="9.5" r="0.6" fill="currentColor"/></svg>
          </button>
          <input ref="imageFileInput" type="file" accept="image/png,image/jpeg,image/gif,image/webp" multiple style="display:none;" @change="onImagePicked" />
          <button class="btn btn-icon" type="button" title="选择图片（可多张）" :disabled="!wsConnected" @click="imageFileInput?.click()">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="M21 16l-5-5-4 4-2-2-5 5"/></svg>
          </button>
          <input ref="attachFileInput" type="file" style="display:none;" @change="onFilePicked" />
          <button class="btn btn-icon" type="button" title="发送文件" :disabled="!wsConnected || sending" @click="attachFileInput?.click()">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21.44 11.05l-8.49 8.49a5 5 0 0 1-7.07-7.07l8.49-8.49a3.5 3.5 0 0 1 4.95 4.95l-8.49 8.49a2 2 0 0 1-2.83-2.83l7.78-7.78"/></svg>
          </button>
          <input
            v-model="newMessage"
            class="form-input"
            style="flex:1;"
            placeholder="输入消息…（可直接粘贴图片，支持多张）"
            @keyup.enter="send"
            @paste="onPaste"
          />
          <button class="btn btn-primary" @click="send" :disabled="!wsConnected || sending || (!newMessage.trim() && !pendingImages.length)">{{ sendButtonLabel }}</button>
        </div>

        <div v-if="previewImageUrl" class="dialog-overlay" @click.self="previewImageUrl = ''">
          <img :src="previewImageUrl" style="max-width:90vw;max-height:90vh;border-radius:8px;" />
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
import UserAvatar from '../../components/UserAvatar.vue'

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
const moderationNotice = ref('')
let pendingModerationText: { clientId: string; text: string } | null = null
const agents = ref<any[]>([])
const msgBox = ref<HTMLDivElement>()
const showCreate = ref(false)
const roomForm = ref({ name: '', description: '', tagsText: '' })

const quoting = ref<{ id: number; nickname: string; content: string } | null>(null)
const imageFileInput = ref<HTMLInputElement>()
const attachFileInput = ref<HTMLInputElement>()
const uploadError = ref('')
const showEmoji = ref(false)
const emojiPanel = ref<HTMLDivElement>()
const emojiGroups = [
  { name: '常用', list: ['😀','😄','😁','😆','😊','🙂','😉','😍','😘','😜','🤗','🤔','😐','😴','😎','🥳','😭','😂','🤣','😅','😳','😱','😡','🥺','😇','🤩','😏','🙄'] },
  { name: '手势', list: ['👍','👎','👌','✌️','🤝','👏','🙌','🙏','💪','👋','🤙','🫶','✊','👉','👈','☝️'] },
  { name: '职场', list: ['💼','📈','📊','📝','📌','💡','🎯','🚀','⭐','🔥','✅','❌','⏰','📚','🎓','💰','🏆','🤖'] },
  { name: '心情', list: ['❤️','💔','💯','🎉','🎊','☕','🌈','🌟','😤','🥱','🫡','🤯','😮‍💨','😬','🫠'] },
]
const previewImageUrl = ref('')

type PendingImage = { id: string; file: File; previewUrl: string; status: 'ready' | 'uploading' | 'error' }
const pendingImages = ref<PendingImage[]>([])
const sending = ref(false)
let pendingSeq = 0

const sendButtonLabel = computed(() => {
  if (!wsConnected.value) return '连接中…'
  if (sending.value) return '发送中…'
  return '发送'
})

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

function clearPendingImages() {
  pendingImages.value.forEach(p => URL.revokeObjectURL(p.previewUrl))
  pendingImages.value = []
}

async function openRoom(roomId: number, isSingle: boolean) {
  messages.value = []
  members.value = []
  quoting.value = null
  uploadError.value = ''
  clearPendingImages()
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
      if (pendingModerationText && data.client_id === pendingModerationText.clientId) {
        pendingModerationText = null
      }
      upsert({
        id: data.id,
        client_id: data.client_id,
        user_id: data.user_id,
        username: data.username,
        avatar: data.avatar,
        content: data.content,
        message_type: data.message_type || 'text',
        attachment_url: data.attachment_url || '',
        quote: data.quote || null,
        created_at: data.timestamp,
        display_order: data.display_order,
      })
    } else if (data.type === 'moderation_blocked') {
      moderationNotice.value = data.message || '你的发言涉及违规风险，已被系统拦截，需管理员审核通过后才能发送给其他人。'
      // 把被拦截的文字还给输入框，方便修改后再发，而不是让用户以为消息凭空消失
      if (pendingModerationText && pendingModerationText.clientId === data.client_id && !newMessage.value.trim()) {
        newMessage.value = pendingModerationText.text
      }
      pendingModerationText = null
    } else if (data.type === 'recall') {
      const idx = messages.value.findIndex(m => m.id === data.id)
      if (idx >= 0) {
        messages.value[idx] = { ...messages.value[idx], is_recalled: true, content: '', attachment_url: '' }
        messages.value = [...messages.value]
      }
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
  if (current.value?.isSingle && (msg.content || msg.message_type === 'image' || msg.message_type === 'file')) {
    const row = directs.value.find(d => d.id === current.value.id)
    if (row) {
      row.last_message = msg.message_type === 'image' ? '[图片]' : (msg.message_type === 'file' ? '[文件]' : msg.content)
      row.last_time = msg.created_at || msg.timestamp
      directs.value.sort((a, b) => (b.last_time || '').localeCompare(a.last_time || ''))
    }
  }
  scrollBottom()
}

async function send() {
  if (!ws || !wsConnected.value || sending.value) return
  const hasText = !!newMessage.value.trim()
  if (!hasText && !pendingImages.value.length) return

  moderationNotice.value = ''
  sending.value = true
  try {
    // 先按顺序把暂存图片逐张上传并发送
    if (pendingImages.value.length) {
      const queue = [...pendingImages.value]
      for (const img of queue) {
        const url = await uploadImage(img)
        if (url) {
          sendImageMessage(url)
          removePending(img.id)
        }
      }
    }
    // 再发文字（如果有）
    if (hasText && ws && wsConnected.value) {
      localMessageSeq += 1
      const clientId = `user-msg-${Date.now()}-${localMessageSeq}`
      pendingModerationText = { clientId, text: newMessage.value }
      ws.send(JSON.stringify({
        type: 'message',
        message_type: 'text',
        content: newMessage.value,
        client_id: clientId,
        reply_to_id: quoting.value?.id || null,
      }))
      newMessage.value = ''
    }
    quoting.value = null
  } finally {
    sending.value = false
  }
}

function insertEmoji(e: string) { newMessage.value += e }

function mention(name: string) { newMessage.value = `@${name} ` }
function renderAi(text: string) { return renderAiMarkdown(text) }

function recalledText(m: any) {
  return `${isMe(m) ? '你' : (m.nickname || m.username || '对方')} 撤回了一条消息`
}

function startQuote(m: any) {
  if (m.is_recalled) return
  const preview = m.message_type === 'image' ? '[图片]' : (m.message_type === 'file' ? '[文件]' : (m.content || ''))
  const who = m.user_id === 0 ? (m.nickname || m.username || 'AI') : (m.nickname || m.username || '用户')
  quoting.value = { id: m.id, nickname: who, content: preview.length > 60 ? preview.slice(0, 60) + '…' : preview }
}
function cancelQuote() { quoting.value = null }

function openImagePreview(url: string) { if (url) previewImageUrl.value = url }

function onImagePicked(e: Event) {
  const input = e.target as HTMLInputElement
  const files = Array.from(input.files || [])
  input.value = ''
  files.forEach(stageImage)
}

/** 从粘贴板检测图片，加入待发送区（不再自动发送）；不影响普通文本粘贴。 */
function onPaste(e: ClipboardEvent) {
  const items = e.clipboardData?.items
  if (!items || !current.value) return
  let picked = false
  for (const item of items) {
    if (item.kind === 'file' && item.type.startsWith('image/')) {
      const file = item.getAsFile()
      if (file) { stageImage(file); picked = true }
    }
  }
  // 命中图片时阻止默认粘贴（避免把文件名等塞进输入框）；纯文本照常粘贴
  if (picked) e.preventDefault()
}

/** 校验并把图片加入待发送预览区。 */
function stageImage(file: File) {
  if (!file.type.startsWith('image/')) return
  if (file.size > 8 * 1024 * 1024) {
    uploadError.value = `「${file.name || '图片'}」过大（上限 8MB）`
    return
  }
  uploadError.value = ''
  pendingSeq += 1
  pendingImages.value.push({
    id: `pending-${Date.now()}-${pendingSeq}`,
    file,
    previewUrl: URL.createObjectURL(file),
    status: 'ready',
  })
}

function removePending(id: string) {
  const idx = pendingImages.value.findIndex(p => p.id === id)
  if (idx < 0) return
  URL.revokeObjectURL(pendingImages.value[idx].previewUrl)
  pendingImages.value.splice(idx, 1)
}

/** 上传单张暂存图片，返回可访问 URL；失败返回空串并标红。 */
async function uploadImage(img: PendingImage): Promise<string> {
  if (!current.value) return ''
  img.status = 'uploading'
  try {
    const form = new FormData()
    form.append('file', img.file)
    const res: any = await api.post(`/api/v1/chat/rooms/${current.value.id}/upload`, form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
    if (res.code !== 200) throw new Error(res.message)
    return res.data.url
  } catch (e: any) {
    img.status = 'error'
    uploadError.value = e?.message || '图片上传失败'
    return ''
  }
}

function sendImageMessage(url: string) {
  if (!ws || !wsConnected.value) return
  localMessageSeq += 1
  ws.send(JSON.stringify({
    type: 'message',
    message_type: 'image',
    attachment_url: url,
    client_id: `user-msg-${Date.now()}-${localMessageSeq}`,
    reply_to_id: quoting.value?.id || null,
  }))
  quoting.value = null
}

function formatFileSize(bytes: number): string {
  const n = Number(bytes) || 0
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / 1024 / 1024).toFixed(1)} MB`
}

async function onFilePicked(e: Event) {
  const input = e.target as HTMLInputElement
  const file = (input.files || [])[0]
  input.value = ''
  if (!file || !current.value || !ws || !wsConnected.value) return
  if (file.size > 20 * 1024 * 1024) {
    uploadError.value = `「${file.name}」过大（上限 20MB）`
    return
  }
  uploadError.value = ''
  sending.value = true
  try {
    const form = new FormData()
    form.append('file', file)
    const res: any = await api.post(`/api/v1/chat/rooms/${current.value.id}/upload-file`, form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
    if (res.code !== 200) throw new Error(res.message)
    localMessageSeq += 1
    ws.send(JSON.stringify({
      type: 'message',
      message_type: 'file',
      attachment_url: res.data.url,
      attachment_name: res.data.name,
      attachment_size: res.data.size,
      content: res.data.name,
      client_id: `user-msg-${Date.now()}-${localMessageSeq}`,
      reply_to_id: quoting.value?.id || null,
    }))
    quoting.value = null
  } catch (err: any) {
    uploadError.value = err?.message || '文件上传失败'
  } finally {
    sending.value = false
  }
}

function recallMessage(m: any) {
  if (!ws || !wsConnected.value || !m.id) return
  ws.send(JSON.stringify({ type: 'recall', message_id: m.id }))
}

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
  // 历史消息从 SQLite 读回后会丢失时区（形如 2026-07-01T03:37:00），
  // 浏览器会误当本地时间。这里对"无时区"字符串统一按 UTC 解析，
  // 再强制以北京时间（Asia/Shanghai）展示。
  let s = t
  const hasTz = /[zZ]$|[+-]\d{2}:?\d{2}$/.test(s)
  if (!hasTz) s = s.replace(' ', 'T') + 'Z'
  const d = new Date(s)
  return Number.isNaN(d.getTime())
    ? ''
    : d.toLocaleTimeString('zh-CN', { hour12: false, hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Shanghai' })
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
function onDocClick(e: MouseEvent) {
  if (!showEmoji.value) return
  const t = e.target as Node
  if (emojiPanel.value && !emojiPanel.value.contains(t) && !(t as HTMLElement).closest?.('[title="表情"]')) {
    showEmoji.value = false
  }
}
onMounted(() => document.addEventListener('click', onDocClick))
onUnmounted(() => { if (ws) ws.close(); clearPendingImages(); document.removeEventListener('click', onDocClick) })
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

/* ---- 消息行：头像 + 内容列 ---- */
.msg-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin-bottom: 16px;
}
.msg-row.me {
  flex-direction: row-reverse;
}
.msg-col {
  display: flex;
  flex-direction: column;
  max-width: 75%;
  min-width: 0;
}
.msg-row.me .msg-col {
  align-items: flex-end;
}
.msg-row:not(.me) .msg-col {
  align-items: flex-start;
}
.msg-meta { margin-bottom: 4px; }

.ai-avatar-badge {
  flex-shrink: 0;
  width: 32px;
  height: 32px;
  border-radius: 50%;
  border: 1px solid var(--accent-sage);
  color: var(--accent-sage);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  font-weight: 700;
}

.msg-bubble-wrap {
  position: relative;
  display: inline-flex;
  flex-direction: column;
  max-width: 100%;
}
.msg-bubble { max-width: 100%; }

.msg-actions {
  position: absolute;
  top: -22px;
  right: 0;
  display: flex;
  gap: 6px;
  opacity: 0;
  transition: opacity 0.15s;
  pointer-events: none;
}
.msg-bubble-wrap:hover .msg-actions {
  opacity: 1;
  pointer-events: auto;
}
.msg-action-btn {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 10px;
  border: 1px solid var(--border-light);
  background: var(--bg-primary);
  color: var(--text-secondary);
  cursor: pointer;
  white-space: nowrap;
}
.msg-action-btn:hover { background: var(--bg-tertiary); }

.msg-quote {
  font-size: 12px;
  color: var(--text-tertiary);
  background: rgba(0, 0, 0, 0.05);
  border-left: 3px solid var(--accent-sage);
  padding: 4px 8px;
  border-radius: 4px;
  margin-bottom: 6px;
  max-width: 320px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.msg-quote-name { font-weight: 600; color: var(--text-secondary); }

.msg-image {
  display: block;
  max-width: 240px;
  max-height: 240px;
  border-radius: 8px;
  cursor: pointer;
  object-fit: cover;
}

.msg-file {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 200px;
  max-width: 280px;
  padding: 8px 12px;
  border: 1px solid var(--border-light);
  border-radius: 8px;
  background: var(--bg-secondary);
  text-decoration: none;
  color: inherit;
}
.msg-file:hover { background: var(--bg-tertiary); }
.msg-file-icon { flex-shrink: 0; color: var(--accent-sage, #6b8e6b); }
.msg-file-info { display: flex; flex-direction: column; min-width: 0; }
.msg-file-name { font-size: 13px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.msg-file-size { font-size: 11px; color: var(--text-tertiary); margin-top: 2px; }

.emoji-panel {
  position: absolute;
  bottom: 60px;
  left: 24px;
  width: 320px;
  max-height: 260px;
  overflow-y: auto;
  padding: 10px 12px;
  background: var(--bg-primary, #fff);
  border: 1px solid var(--border-light);
  border-radius: 12px;
  box-shadow: 0 8px 28px rgba(0, 0, 0, 0.14);
  z-index: 50;
}
.emoji-group + .emoji-group { margin-top: 8px; }
.emoji-group-title { font-size: 11px; color: var(--text-tertiary); margin: 4px 2px; }
.emoji-grid { display: grid; grid-template-columns: repeat(8, 1fr); gap: 2px; }
.emoji-item {
  border: none;
  background: none;
  cursor: pointer;
  font-size: 20px;
  line-height: 1;
  padding: 5px;
  border-radius: 6px;
}
.emoji-item:hover { background: var(--bg-secondary); }

.msg-recalled-row {
  text-align: center;
  font-size: 12px;
  color: var(--text-tertiary);
  margin: 4px 0 16px;
}

.quote-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 24px;
  background: var(--bg-secondary);
  border-top: 1px solid var(--border-light);
  font-size: 12px;
}
.quote-bar-text {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--text-secondary);
}
.quote-bar-close {
  border: none;
  background: transparent;
  color: var(--text-tertiary);
  cursor: pointer;
  font-size: 14px;
  line-height: 1;
  padding: 2px 6px;
}
.quote-bar-close:hover { color: var(--danger); }

.pending-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  padding: 10px 24px 0;
}
.pending-thumb {
  position: relative;
  width: 64px;
  height: 64px;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid var(--border-light);
  background: var(--bg-tertiary);
}
.pending-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.pending-mask {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  color: #fff;
  background: rgba(0, 0, 0, 0.45);
}
.pending-mask-error { background: rgba(200, 60, 40, 0.6); }
.moderation-notice {
  margin: 6px 24px 0;
  padding: 8px 12px;
  border-radius: 8px;
  background: rgba(200, 60, 40, 0.08);
  border: 1px solid rgba(200, 60, 40, 0.28);
  color: var(--danger);
  font-size: 12.5px;
  line-height: 1.5;
}
.pending-remove {
  position: absolute;
  top: 2px;
  right: 2px;
  width: 18px;
  height: 18px;
  border: none;
  border-radius: 50%;
  background: rgba(0, 0, 0, 0.55);
  color: #fff;
  font-size: 11px;
  line-height: 1;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
}
.pending-remove:hover { background: rgba(0, 0, 0, 0.8); }

.btn-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  flex-shrink: 0;
  border: 1px solid var(--border-light);
  background: var(--bg-primary);
  color: var(--text-secondary);
  border-radius: 8px;
  cursor: pointer;
}
.btn-icon:hover { background: var(--bg-tertiary); }
.btn-icon:disabled { opacity: 0.5; cursor: not-allowed; }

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
