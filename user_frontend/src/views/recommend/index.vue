<template>
  <div>
    <div class="card" style="background:var(--bg-secondary);">
      <p style="margin:0;" v-if="profileText">
        基于你的画像「<strong>{{ profileText }}</strong>」，系统按专业、意向城市、目标岗位计算相似度，为你推荐讨论组。
      </p>
      <p style="margin:0;" v-else>
        完善<router-link to="/profile">个人画像</router-link>后，这里会基于专业、意向城市、目标岗位为你推荐匹配的讨论组。
      </p>
    </div>

    <!-- 推荐同学 -->
    <h3 class="section-title">相似画像 · 推荐同学</h3>
    <div v-if="loadingUsers" class="empty-state">加载中…</div>
    <div v-else-if="!users.length" class="empty-state">暂无推荐同学<br>完善画像后更易匹配到相似的同学</div>
    <div v-else class="agent-grid" style="margin-bottom:32px;">
      <div v-for="u in users" :key="u.id" class="match-card">
        <div class="row" style="justify-content:space-between;align-items:flex-start;">
          <div class="row">
            <div class="agent-avatar" style="margin-bottom:0;">{{ (u.nickname || u.username || '同').slice(0,1) }}</div>
            <div>
              <div style="font-weight:600;">{{ u.nickname || u.username }}</div>
              <div class="muted" style="font-size:12px;">{{ [u.major, u.target_city].filter(Boolean).join(' · ') || '—' }}</div>
            </div>
          </div>
          <div style="text-align:right;">
            <div class="match-score">{{ u.score }}</div>
            <div class="muted" style="font-size:11px;">匹配分</div>
          </div>
        </div>
        <div class="muted" style="font-size:13px;">{{ u.reason }}</div>
        <div class="row" v-if="u.skills?.length">
          <span v-for="s in u.skills.slice(0,4)" :key="s" class="tag">{{ s }}</span>
        </div>
        <div class="row" style="justify-content:flex-end;gap:8px;">
          <button
            v-if="u.relation === 'friend'"
            class="btn btn-sm btn-primary"
            @click="startDirect(u)"
            :disabled="dmLoading === u.id"
          >{{ dmLoading === u.id ? '打开中…' : '发消息' }}</button>
          <button
            v-else-if="u.relation === 'none' || u.relation === 'rejected'"
            class="btn btn-sm btn-primary"
            @click="applyFriend(u)"
            :disabled="applyLoading === u.id"
          >{{ applyLoading === u.id ? '申请中…' : '加好友' }}</button>
          <span v-else-if="u.relation === 'pending_sent'" class="tag tag-warning">已申请</span>
          <span v-else-if="u.relation === 'pending_received'" class="tag tag-info">待你处理</span>
        </div>
      </div>
    </div>

    <h3 class="section-title">推荐讨论组</h3>
    <div v-if="loading" class="empty-state">加载中…</div>
    <div v-else-if="!rooms.length" class="empty-state">暂无推荐<br>完善画像或等待更多讨论群创建后再来看看</div>
    <div v-else class="agent-grid">
      <div v-for="r in rooms" :key="r.id" class="match-card">
        <div class="row" style="justify-content:space-between;align-items:flex-start;">
          <div>
            <div style="font-weight:600;font-size:16px;font-family:var(--font-serif);">{{ r.name }}</div>
            <div class="muted" style="font-size:12px;margin-top:4px;">{{ r.member_count }} 人</div>
          </div>
          <div style="text-align:right;">
            <div class="match-score">{{ r.match_score }}</div>
            <div class="muted" style="font-size:11px;">匹配分</div>
          </div>
        </div>
        <div class="muted" style="font-size:13px;">{{ r.match_reason }}</div>
        <div class="row" v-if="r.tags?.length">
          <span v-for="t in r.tags" :key="t" class="tag">{{ t }}</span>
        </div>
        <div class="row" style="justify-content:flex-end;">
          <button class="btn btn-sm btn-primary" @click="joinAndGo(r)">加入群聊</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import api from '../../api'
import { useAuthStore } from '../../stores/auth'

const router = useRouter()
const authStore = useAuthStore()
const rooms = ref<any[]>([])
const loading = ref(false)
const users = ref<any[]>([])
const loadingUsers = ref(false)
const dmLoading = ref<number | null>(null)
const applyLoading = ref<number | null>(null)

const profileText = computed(() => {
  const u: any = authStore.user || {}
  return [u.major, u.target_city, u.target_position].filter(Boolean).join(' · ')
})

async function fetchRecommended() {
  loading.value = true
  try { const res: any = await api.get('/api/v1/chat/recommended'); rooms.value = res.data || [] }
  catch { rooms.value = [] } finally { loading.value = false }
}

async function fetchUsers() {
  loadingUsers.value = true
  try { const res: any = await api.get('/api/v1/portal/recommended-users'); users.value = res.data || [] }
  catch { users.value = [] } finally { loadingUsers.value = false }
}

async function joinAndGo(r: any) {
  try { await api.post(`/api/v1/chat/rooms/${r.id}/join`) } catch {}
  router.push('/chat')
}

async function startDirect(u: any) {
  dmLoading.value = u.id
  try {
    const res: any = await api.post(`/api/v1/portal/direct/${u.id}`)
    if (res.code !== 200) throw new Error(res.message)
    router.push({ path: '/chat', query: { dm: String(res.data.id) } })
  } catch {
    // ignore
  } finally {
    dmLoading.value = null
  }
}

async function applyFriend(u: any) {
  applyLoading.value = u.id
  try {
    const res: any = await api.post('/api/v1/friends/request', { user_id: u.id })
    if (res.code === 200) u.relation = 'pending_sent'
  } catch { /* ignore */ } finally {
    applyLoading.value = null
  }
}

onMounted(() => { fetchUsers(); fetchRecommended() })
</script>
