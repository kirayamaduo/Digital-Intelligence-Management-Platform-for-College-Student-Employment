<template>
  <div>
    <div class="card">
      <div class="feed-tabs">
        <button class="feed-tab" :class="{ active: tab === 'list' }" @click="tab = 'list'">
          我的好友
          <span v-if="friends.length" class="count">{{ friends.length }}</span>
        </button>
        <button class="feed-tab" :class="{ active: tab === 'incoming' }" @click="switchIncoming">
          好友申请
          <span v-if="incoming.length" class="badge">{{ incoming.length }}</span>
        </button>
        <button class="feed-tab" :class="{ active: tab === 'outgoing' }" @click="switchOutgoing">
          我的申请
          <span v-if="outgoing.length" class="count">{{ outgoing.length }}</span>
        </button>
        <button class="feed-tab" :class="{ active: tab === 'search' }" @click="tab = 'search'">搜索添加</button>
      </div>

      <!-- 好友列表 -->
      <div v-if="tab === 'list'">
        <div class="row" style="flex-wrap:nowrap;margin-bottom:4px;">
          <input v-model="friendFilter" class="form-input" style="flex:1;" placeholder="在好友中筛选（昵称 / 备注 / 专业）…" />
        </div>
        <div v-if="loading" class="empty-state">加载中…</div>
        <div v-else-if="!friends.length" class="empty-state">还没有好友，去「搜索添加」认识同学吧</div>
        <div v-else-if="!filteredFriends.length" class="empty-state">没有匹配的好友</div>
        <div v-else class="friend-list">
          <div v-for="f in filteredFriends" :key="f.id" class="friend-item">
            <UserAvatar :src="f.avatar" :name="f.remark || f.nickname || f.username" :size="40" />
            <div style="flex:1;min-width:0;">
              <div class="friend-name">
                {{ f.remark || f.nickname || f.username }}
                <span v-if="f.remark" class="muted" style="font-size:12px;font-weight:400;">（{{ f.nickname || f.username }}）</span>
              </div>
              <div class="muted" style="font-size:12px;">{{ [f.major, f.target_city, f.target_position].filter(Boolean).join(' · ') || '暂无画像' }}</div>
            </div>
            <button class="btn btn-sm btn-primary" @click="openChat(f.id)">发消息</button>
            <button class="btn btn-sm" @click="openRemark(f)">备注</button>
            <button class="btn btn-sm btn-danger-text" @click="askRemove(f)">删除</button>
          </div>
        </div>
      </div>

      <!-- 好友申请（别人发给我的） -->
      <div v-if="tab === 'incoming'">
        <div v-if="!incoming.length" class="empty-state">暂无待处理的好友申请</div>
        <div v-else class="friend-list">
          <div v-for="r in incoming" :key="r.request_id" class="friend-item">
            <UserAvatar :src="r.user.avatar" :name="r.user.nickname || r.user.username" :size="40" />
            <div style="flex:1;min-width:0;">
              <div class="friend-name">{{ r.user.nickname || r.user.username }}</div>
              <div class="muted" style="font-size:12px;">{{ [r.user.major, r.user.target_city].filter(Boolean).join(' · ') || formatTime(r.created_at) }}</div>
            </div>
            <button class="btn btn-sm btn-primary" @click="accept(r.request_id)">同意</button>
            <button class="btn btn-sm" @click="reject(r.request_id)">拒绝</button>
          </div>
        </div>
      </div>

      <!-- 我发出的申请 -->
      <div v-if="tab === 'outgoing'">
        <div v-if="!outgoing.length" class="empty-state">你还没有发出待处理的好友申请</div>
        <div v-else class="friend-list">
          <div v-for="r in outgoing" :key="r.request_id" class="friend-item">
            <UserAvatar :src="r.user.avatar" :name="r.user.nickname || r.user.username" :size="40" />
            <div style="flex:1;min-width:0;">
              <div class="friend-name">{{ r.user.nickname || r.user.username }}</div>
              <div class="muted" style="font-size:12px;">申请于 {{ formatTime(r.created_at) }} · 等待对方处理</div>
            </div>
            <span class="tag tag-warning">待通过</span>
            <button class="btn btn-sm btn-danger-text" @click="cancelRequest(r.request_id)">撤回</button>
          </div>
        </div>
      </div>

      <!-- 搜索添加 -->
      <div v-if="tab === 'search'">
        <div class="row" style="flex-wrap:nowrap;">
          <input v-model="keyword" class="form-input" style="flex:1;" placeholder="搜索用户名或昵称…" @keyup.enter="search" />
          <button class="btn" @click="showAdvanced = !showAdvanced">{{ showAdvanced ? '收起筛选' : '按画像筛选' }}</button>
          <button class="btn btn-primary" @click="search" :disabled="searching">{{ searching ? '搜索中…' : '搜索' }}</button>
        </div>
        <div v-if="showAdvanced" class="row" style="margin-top:10px;gap:8px;flex-wrap:wrap;">
          <input v-model="fMajor" class="form-input" style="flex:1;min-width:140px;" placeholder="专业，如 计算机" @keyup.enter="search" />
          <input v-model="fCity" class="form-input" style="flex:1;min-width:140px;" placeholder="意向城市，如 杭州" @keyup.enter="search" />
          <input v-model="fPosition" class="form-input" style="flex:1;min-width:140px;" placeholder="目标岗位，如 前端" @keyup.enter="search" />
        </div>
        <div v-if="searchResults.length" class="friend-list" style="margin-top:16px;">
          <div v-for="u in searchResults" :key="u.id" class="friend-item">
            <UserAvatar :src="u.avatar" :name="u.nickname || u.username" :size="40" />
            <div style="flex:1;min-width:0;">
              <div class="friend-name">{{ u.nickname || u.username }} <span class="muted" style="font-size:12px;font-weight:400;">@{{ u.username }}</span></div>
              <div class="muted" style="font-size:12px;">{{ [u.major, u.target_city, u.target_position].filter(Boolean).join(' · ') || '暂无画像' }}</div>
            </div>
            <button v-if="u.relation === 'none' || u.relation === 'rejected'" class="btn btn-sm btn-primary" @click="apply(u)">加好友</button>
            <span v-else-if="u.relation === 'friend'" class="tag tag-success">已是好友</span>
            <span v-else-if="u.relation === 'pending_sent'" class="tag tag-warning">已申请</span>
            <span v-else-if="u.relation === 'pending_received'" class="tag tag-info">待你处理</span>
            <span v-else class="tag">不可添加</span>
          </div>
        </div>
        <div v-else-if="searched && !searching" class="empty-state" style="margin-top:16px;">未找到匹配用户</div>
      </div>
    </div>

    <!-- 备注编辑弹窗 -->
    <div v-if="remarkTarget" class="modal-mask" @click.self="remarkTarget = null">
      <div class="modal-box">
        <h4 class="modal-title">设置好友备注</h4>
        <p class="muted" style="font-size:13px;margin:0 0 12px;">对「{{ remarkTarget.nickname || remarkTarget.username }}」的备注仅你自己可见</p>
        <input v-model="remarkText" class="form-input" maxlength="50" placeholder="留空则清除备注" @keyup.enter="saveRemark" />
        <div class="row" style="justify-content:flex-end;margin-top:16px;">
          <button class="btn btn-sm" @click="remarkTarget = null">取消</button>
          <button class="btn btn-sm btn-primary" @click="saveRemark">保存</button>
        </div>
      </div>
    </div>

    <!-- 删除确认弹窗 -->
    <div v-if="removeTarget" class="modal-mask" @click.self="removeTarget = null">
      <div class="modal-box">
        <h4 class="modal-title">删除好友</h4>
        <p style="font-size:14px;margin:0 0 4px;">确定删除好友「{{ removeTarget.remark || removeTarget.nickname || removeTarget.username }}」？</p>
        <p class="muted" style="font-size:13px;margin:0;">删除后将无法继续私聊，历史聊天记录仍会保留。</p>
        <div class="row" style="justify-content:flex-end;margin-top:16px;">
          <button class="btn btn-sm" @click="removeTarget = null">取消</button>
          <button class="btn btn-sm btn-danger" @click="confirmRemove">删除</button>
        </div>
      </div>
    </div>

    <!-- Toast -->
    <transition name="toast-fade">
      <div v-if="toast.text" class="toast" :class="toast.ok ? 'toast-ok' : 'toast-err'">{{ toast.text }}</div>
    </transition>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import api from '../../api'
import UserAvatar from '../../components/UserAvatar.vue'

const router = useRouter()

const tab = ref<'list' | 'incoming' | 'outgoing' | 'search'>('list')
const friends = ref<any[]>([])
const incoming = ref<any[]>([])
const outgoing = ref<any[]>([])
const searchResults = ref<any[]>([])
const keyword = ref('')
const fMajor = ref('')
const fCity = ref('')
const fPosition = ref('')
const showAdvanced = ref(false)
const friendFilter = ref('')
const loading = ref(false)
const searching = ref(false)
const searched = ref(false)

const remarkTarget = ref<any | null>(null)
const remarkText = ref('')
const removeTarget = ref<any | null>(null)

const toast = ref<{ text: string; ok: boolean }>({ text: '', ok: true })
let toastTimer: number | undefined
function showToast(text: string, ok = true) {
  toast.value = { text, ok }
  if (toastTimer) window.clearTimeout(toastTimer)
  toastTimer = window.setTimeout(() => { toast.value = { text: '', ok } }, 2600)
}

const filteredFriends = computed(() => {
  const kw = friendFilter.value.trim().toLowerCase()
  if (!kw) return friends.value
  return friends.value.filter(f =>
    [f.remark, f.nickname, f.username, f.major, f.target_city, f.target_position]
      .filter(Boolean).some((v: string) => String(v).toLowerCase().includes(kw))
  )
})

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

async function fetchOutgoing() {
  try {
    const res: any = await api.get('/api/v1/friends/outgoing')
    outgoing.value = res.data || []
  } catch { outgoing.value = [] }
}

function switchIncoming() { tab.value = 'incoming'; fetchIncoming() }
function switchOutgoing() { tab.value = 'outgoing'; fetchOutgoing() }

async function search() {
  const hasFilter = keyword.value.trim() || fMajor.value.trim() || fCity.value.trim() || fPosition.value.trim()
  if (!hasFilter) { showToast('请输入关键词或选择筛选条件', false); return }
  searching.value = true
  searched.value = true
  try {
    const res: any = await api.get('/api/v1/friends/search', {
      params: {
        q: keyword.value.trim() || undefined,
        major: fMajor.value.trim() || undefined,
        city: fCity.value.trim() || undefined,
        position: fPosition.value.trim() || undefined,
      },
    })
    searchResults.value = res.data || []
  } catch { searchResults.value = [] } finally { searching.value = false }
}

async function apply(u: any) {
  try {
    const res: any = await api.post('/api/v1/friends/request', { user_id: u.id })
    if (res.code !== 200) throw new Error(res.message)
    u.relation = 'pending_sent'
    showToast('好友申请已发送')
    fetchOutgoing()
  } catch (e: any) { showToast(e?.message || '发送失败', false) }
}

async function accept(rid: number) {
  try {
    await api.post(`/api/v1/friends/${rid}/accept`)
    fetchIncoming()
    fetchFriends()
    showToast('已添加为好友')
  } catch { showToast('操作失败', false) }
}

async function reject(rid: number) {
  try {
    await api.post(`/api/v1/friends/${rid}/reject`)
    fetchIncoming()
    showToast('已拒绝该申请')
  } catch { showToast('操作失败', false) }
}

async function cancelRequest(rid: number) {
  try {
    await api.delete(`/api/v1/friends/request/${rid}`)
    fetchOutgoing()
    showToast('已撤回申请')
  } catch { showToast('撤回失败', false) }
}

function openRemark(f: any) {
  remarkTarget.value = f
  remarkText.value = f.remark || ''
}

async function saveRemark() {
  const f = remarkTarget.value
  if (!f) return
  try {
    const res: any = await api.patch(`/api/v1/friends/${f.id}/remark`, { remark: remarkText.value.trim() })
    if (res.code !== 200) throw new Error(res.message)
    f.remark = res.data?.remark || ''
    remarkTarget.value = null
    showToast('备注已更新')
  } catch (e: any) { showToast(e?.message || '保存失败', false) }
}

function askRemove(f: any) { removeTarget.value = f }

async function confirmRemove() {
  const f = removeTarget.value
  if (!f) return
  try {
    await api.delete(`/api/v1/friends/${f.id}`)
    removeTarget.value = null
    fetchFriends()
    showToast('已删除好友')
  } catch { showToast('删除失败', false) }
}

async function openChat(uid: number) {
  try {
    const res: any = await api.post(`/api/v1/portal/direct/${uid}`)
    if (res.code !== 200) throw new Error(res.message)
    router.push({ path: '/chat', query: { dm: String(res.data.id) } })
  } catch (e: any) {
    showToast(e?.message || '无法发起私聊', false)
  }
}

function formatTime(t: string) {
  if (!t) return ''
  const d = new Date(t)
  return Number.isNaN(d.getTime()) ? t : d.toLocaleString('zh-CN', { hour12: false })
}

onMounted(() => { fetchFriends(); fetchIncoming(); fetchOutgoing() })
</script>

<style scoped>
.badge {
  display: inline-block; min-width: 16px; height: 16px; padding: 0 4px; margin-left: 4px;
  background: var(--accent-vermilion, #C23B22); color: #fff; font-size: 10px; line-height: 16px;
  border-radius: 8px; text-align: center; vertical-align: middle;
}
.count {
  display: inline-block; margin-left: 4px; font-size: 11px; color: var(--text-tertiary);
}
.friend-list { display: flex; flex-direction: column; gap: 10px; margin-top: 16px; }
.friend-item {
  display: flex; align-items: center; gap: 12px; padding: 12px 14px;
  border: 1px solid var(--border-light); border-radius: 8px;
}
.friend-name { font-weight: 600; font-size: 14px; }
.btn-danger-text { color: var(--danger); }

.modal-mask {
  position: fixed; inset: 0; background: rgba(0,0,0,.32); z-index: 200;
  display: flex; align-items: center; justify-content: center; padding: 20px;
}
.modal-box {
  background: var(--bg-primary, #fff); border-radius: 12px; padding: 22px 24px;
  width: 100%; max-width: 380px; box-shadow: 0 12px 40px rgba(0,0,0,.18);
}
.modal-title { margin: 0 0 8px; font-size: 16px; font-weight: 600; }

.toast {
  position: fixed; left: 50%; bottom: 40px; transform: translateX(-50%); z-index: 300;
  padding: 10px 18px; border-radius: 8px; font-size: 13px; color: #fff;
  box-shadow: 0 6px 20px rgba(0,0,0,.2);
}
.toast-ok { background: var(--success, #2E7D32); }
.toast-err { background: var(--danger, #C23B22); }
.toast-fade-enter-active, .toast-fade-leave-active { transition: opacity .25s, transform .25s; }
.toast-fade-enter-from, .toast-fade-leave-to { opacity: 0; transform: translate(-50%, 8px); }
</style>
