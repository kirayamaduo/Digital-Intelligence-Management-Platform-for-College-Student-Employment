<template>
  <div>
    <div class="card">
      <div class="feed-tabs">
        <button class="feed-tab" :class="{ active: tab === 'list' }" @click="tab = 'list'">我的好友</button>
        <button class="feed-tab" :class="{ active: tab === 'incoming' }" @click="switchIncoming">
          好友申请
          <span v-if="incoming.length" class="badge">{{ incoming.length }}</span>
        </button>
        <button class="feed-tab" :class="{ active: tab === 'search' }" @click="tab = 'search'">搜索添加</button>
      </div>

      <!-- 好友列表 -->
      <div v-if="tab === 'list'">
        <div v-if="loading" class="empty-state">加载中…</div>
        <div v-else-if="!friends.length" class="empty-state">还没有好友，去「搜索添加」认识同学吧</div>
        <div v-else class="friend-list">
          <div v-for="f in friends" :key="f.id" class="friend-item">
            <div class="friend-avatar">{{ (f.nickname || f.username).slice(0, 1) }}</div>
            <div style="flex:1;min-width:0;">
              <div class="friend-name">{{ f.nickname || f.username }}</div>
              <div class="muted" style="font-size:12px;">{{ [f.major, f.target_city, f.target_position].filter(Boolean).join(' · ') || '暂无画像' }}</div>
            </div>
            <button class="btn btn-sm btn-primary" @click="openChat(f.id)">发消息</button>
            <button class="btn btn-sm" @click="removeFriend(f.id)">删除</button>
          </div>
        </div>
      </div>

      <!-- 好友申请 -->
      <div v-if="tab === 'incoming'">
        <div v-if="!incoming.length" class="empty-state">暂无待处理的好友申请</div>
        <div v-else class="friend-list">
          <div v-for="r in incoming" :key="r.request_id" class="friend-item">
            <div class="friend-avatar">{{ (r.user.nickname || r.user.username).slice(0, 1) }}</div>
            <div style="flex:1;">
              <div class="friend-name">{{ r.user.nickname || r.user.username }}</div>
              <div class="muted" style="font-size:12px;">{{ formatTime(r.created_at) }}</div>
            </div>
            <button class="btn btn-sm btn-primary" @click="accept(r.request_id)">同意</button>
            <button class="btn btn-sm" @click="reject(r.request_id)">拒绝</button>
          </div>
        </div>
      </div>

      <!-- 搜索添加 -->
      <div v-if="tab === 'search'">
        <div class="row" style="flex-wrap:nowrap;">
          <input v-model="keyword" class="form-input" style="flex:1;" placeholder="搜索用户名或昵称…" @keyup.enter="search" />
          <button class="btn btn-primary" @click="search" :disabled="searching">{{ searching ? '搜索中…' : '搜索' }}</button>
        </div>
        <div v-if="searchResults.length" class="friend-list" style="margin-top:16px;">
          <div v-for="u in searchResults" :key="u.id" class="friend-item">
            <div class="friend-avatar">{{ (u.nickname || u.username).slice(0, 1) }}</div>
            <div style="flex:1;">
              <div class="friend-name">{{ u.nickname || u.username }} <span class="muted" style="font-size:12px;">@{{ u.username }}</span></div>
              <div class="muted" style="font-size:12px;">{{ [u.major, u.target_city].filter(Boolean).join(' · ') }}</div>
            </div>
            <button v-if="u.relation === 'none'" class="btn btn-sm btn-primary" @click="apply(u.id)">加好友</button>
            <span v-else-if="u.relation === 'friend'" class="tag tag-success">已是好友</span>
            <span v-else-if="u.relation === 'pending_sent'" class="tag tag-warning">已申请</span>
            <span v-else-if="u.relation === 'pending_received'" class="tag tag-info">待你处理</span>
            <span v-else class="tag">不可添加</span>
          </div>
        </div>
        <div v-else-if="searched" class="empty-state" style="margin-top:16px;">未找到匹配用户</div>
      </div>
    </div>
    <p v-if="msg" :style="{ color: ok ? 'var(--success)' : 'var(--danger)' }" style="margin-top:10px;font-size:13px;">{{ msg }}</p>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import api from '../../api'

const router = useRouter()

const tab = ref<'list' | 'incoming' | 'search'>('list')
const friends = ref<any[]>([])
const incoming = ref<any[]>([])
const searchResults = ref<any[]>([])
const keyword = ref('')
const loading = ref(false)
const searching = ref(false)
const searched = ref(false)
const msg = ref('')
const ok = ref(false)

async function fetchFriends() {
  loading.value = true
  try {
    const res: any = await api.get('/api/v1/friends')
    friends.value = res.data || []
  } catch { friends.value = [] } finally { loading.value = false }
}

async function fetchIncoming() {
  try {
    const res: any = await api.get('/api/v1/friends/incoming')
    incoming.value = res.data || []
  } catch { incoming.value = [] }
}

function switchIncoming() {
  tab.value = 'incoming'
  fetchIncoming()
}

async function search() {
  if (!keyword.value.trim()) return
  searching.value = true
  searched.value = true
  msg.value = ''
  try {
    const res: any = await api.get('/api/v1/friends/search', { params: { q: keyword.value.trim() } })
    searchResults.value = res.data || []
  } catch { searchResults.value = [] } finally { searching.value = false }
}

async function apply(uid: number) {
  try {
    const res: any = await api.post('/api/v1/friends/request', { user_id: uid })
    if (res.code !== 200) throw new Error(res.message)
    ok.value = true
    msg.value = '好友申请已发送'
    search()
  } catch (e: any) { ok.value = false; msg.value = e?.message || '发送失败' }
}

async function accept(rid: number) {
  try {
    await api.post(`/api/v1/friends/${rid}/accept`)
    fetchIncoming()
    fetchFriends()
    ok.value = true
    msg.value = '已添加为好友'
  } catch { ok.value = false; msg.value = '操作失败' }
}

async function reject(rid: number) {
  try {
    await api.post(`/api/v1/friends/${rid}/reject`)
    fetchIncoming()
  } catch { /* ignore */ }
}

async function removeFriend(uid: number) {
  if (!confirm('确定删除该好友？')) return
  try {
    await api.delete(`/api/v1/friends/${uid}`)
    fetchFriends()
  } catch { /* ignore */ }
}

async function openChat(uid: number) {
  msg.value = ''
  try {
    const res: any = await api.post(`/api/v1/portal/direct/${uid}`)
    if (res.code !== 200) throw new Error(res.message)
    router.push({ path: '/chat', query: { dm: String(res.data.id) } })
  } catch (e: any) {
    ok.value = false
    msg.value = e?.message || '无法发起私聊'
  }
}

function formatTime(t: string) {
  if (!t) return ''
  const d = new Date(t)
  return Number.isNaN(d.getTime()) ? t : d.toLocaleString('zh-CN', { hour12: false })
}

onMounted(() => { fetchFriends(); fetchIncoming() })
</script>

<style scoped>
.badge {
  display: inline-block; min-width: 16px; height: 16px; padding: 0 4px; margin-left: 4px;
  background: var(--accent-vermilion, #C23B22); color: #fff; font-size: 10px; line-height: 16px;
  border-radius: 8px; text-align: center; vertical-align: middle;
}
.friend-list { display: flex; flex-direction: column; gap: 10px; margin-top: 16px; }
.friend-item {
  display: flex; align-items: center; gap: 12px; padding: 12px 14px;
  border: 1px solid var(--border-light); border-radius: 8px;
}
.friend-avatar {
  width: 40px; height: 40px; border-radius: 50%; background: var(--bg-tertiary, #eee);
  display: flex; align-items: center; justify-content: center; font-weight: 600; color: var(--text-secondary);
}
.friend-name { font-weight: 600; font-size: 14px; }
</style>
