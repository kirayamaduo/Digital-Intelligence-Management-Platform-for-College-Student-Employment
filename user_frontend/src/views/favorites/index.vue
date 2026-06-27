<template>
  <div>
    <div class="card">
      <div class="card-header">
        <span class="card-title">我的收藏</span>
        <span class="tag tag-info">岗位 · 资讯稍后看</span>
      </div>
      <p class="muted" style="margin-bottom:14px;font-size:13px;">
        收藏感兴趣的岗位与政策资讯，方便答辩演示与后续查阅。
      </p>

      <div class="feed-tabs">
        <button class="feed-tab" :class="{ active: tab === 'job' }" @click="switchTab('job')">
          岗位收藏<span v-if="jobCount" class="tab-count">{{ jobCount }}</span>
        </button>
        <button class="feed-tab" :class="{ active: tab === 'article' }" @click="switchTab('article')">
          资讯收藏<span v-if="articleCount" class="tab-count">{{ articleCount }}</span>
        </button>
      </div>

      <div v-if="loading" class="empty-state">加载中…</div>
      <div v-else-if="!currentList.length" class="empty-state">
        {{ tab === 'job' ? '还没有收藏岗位' : '还没有收藏资讯' }}
        <div style="margin-top:12px;"><router-link to="/home">去就业资讯浏览 →</router-link></div>
      </div>

      <div v-else class="fav-list">
        <div v-for="f in currentList" :key="f.id" class="fav-item">
          <div class="fav-main" @click="openItem(f)">
            <div class="fav-title">{{ f.item?.title }}</div>
            <div class="muted fav-sub" v-if="tab === 'job'">
              {{ f.item?.company }} · {{ f.item?.city }}
              <span v-if="salaryOf(f.item)" class="tag" style="margin-left:6px;">{{ salaryOf(f.item) }}</span>
            </div>
            <div class="muted fav-sub" v-else>{{ f.item?.summary || '（暂无摘要）' }}</div>
          </div>
          <div class="fav-actions">
            <span class="muted" style="font-size:12px;">{{ formatTime(f.created_at) }}</span>
            <button class="btn btn-sm" @click.stop="remove(f)">取消收藏</button>
          </div>
        </div>
      </div>
    </div>
    <p v-if="msg" :style="{ color: ok ? 'var(--success)' : 'var(--danger)' }" style="font-size:13px;">{{ msg }}</p>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import api from '../../api'

const router = useRouter()
const tab = ref<'job' | 'article'>('job')
const all = ref<any[]>([])
const loading = ref(false)
const msg = ref('')
const ok = ref(true)

const jobCount = computed(() => all.value.filter(f => f.target_type === 'job').length)
const articleCount = computed(() => all.value.filter(f => f.target_type === 'article').length)
const currentList = computed(() => all.value.filter(f => f.target_type === tab.value))

function salaryOf(it: any) {
  if (!it?.salary_min && !it?.salary_max) return ''
  const min = it.salary_min ? Math.round(it.salary_min) : ''
  const max = it.salary_max ? Math.round(it.salary_max) : ''
  return `${min}${min && max ? '-' : ''}${max}K`
}

function formatTime(t: string) {
  if (!t) return ''
  const d = new Date(t)
  return Number.isNaN(d.getTime()) ? t : d.toLocaleString('zh-CN', { hour12: false, month: '2-digit', day: '2-digit' })
}

function openItem(f: any) {
  if (f.target_type === 'job') {
    router.push(`/jobs/${f.target_id}`)
  } else if (f.item?.source_url) {
    window.open(f.item.source_url, '_blank')
  }
}

function switchTab(t: 'job' | 'article') {
  tab.value = t
}

async function load() {
  loading.value = true
  try {
    const res: any = await api.get('/api/v1/favorites')
    all.value = res.data || []
  } catch {
    all.value = []
  } finally {
    loading.value = false
  }
}

async function remove(f: any) {
  msg.value = ''
  try {
    const res: any = await api.delete(`/api/v1/favorites/${f.id}`)
    if (res.code !== 200) throw new Error(res.message)
    all.value = all.value.filter(x => x.id !== f.id)
    ok.value = true
    msg.value = '已取消收藏'
  } catch (e: any) {
    ok.value = false
    msg.value = e?.message || '操作失败'
  }
}

onMounted(load)
</script>

<style scoped>
.fav-list { margin-top: 8px; }
.fav-item {
  display: flex; justify-content: space-between; align-items: flex-start; gap: 16px;
  padding: 14px 0; border-bottom: 1px solid var(--border-light);
}
.fav-item:last-child { border-bottom: none; }
.fav-main { flex: 1; min-width: 0; cursor: pointer; }
.fav-title { font-weight: 600; font-size: 15px; color: var(--text-primary); }
.fav-sub { font-size: 13px; margin-top: 4px; line-height: 1.5; }
.fav-actions { display: flex; flex-direction: column; align-items: flex-end; gap: 8px; flex-shrink: 0; }
.tab-count {
  margin-left: 4px; font-size: 11px; background: var(--bg-secondary); padding: 0 6px;
  border-radius: 10px; color: var(--text-tertiary);
}
.feed-tab.active .tab-count { background: rgba(194,59,34,0.12); color: var(--accent-vermilion); }
</style>
