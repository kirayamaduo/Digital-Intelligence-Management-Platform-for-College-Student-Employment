<template>
  <div>
    <!-- 概览指标 -->
    <div class="stat-grid">
      <div class="card stat-card"><div class="stat-value">{{ overview.total_jobs ?? '-' }}</div><div class="stat-label">在库岗位</div></div>
      <div class="card stat-card"><div class="stat-value">{{ overview.total_articles ?? '-' }}</div><div class="stat-label">政策资讯</div></div>
      <div class="card stat-card"><div class="stat-value">{{ overview.active_agents ?? '-' }}</div><div class="stat-label">数字员工</div></div>
      <div class="card stat-card"><div class="stat-value">{{ overview.active_rooms ?? '-' }}</div><div class="stat-label">活跃讨论群</div></div>
    </div>

    <!-- 信息流 -->
    <div class="card">
      <div class="feed-tabs">
        <button class="feed-tab" :class="{ active: cat === 'job' }" @click="switchCat('job')">岗位信息</button>
        <button class="feed-tab" :class="{ active: cat === 'article' }" @click="switchCat('article')">政策资讯</button>
      </div>

      <div class="toolbar">
        <div class="row" style="flex-wrap:wrap;gap:8px;">
          <input v-model="keyword" class="form-input" style="width:200px;" placeholder="搜索关键词…" @keyup.enter="firstPage" />
          <template v-if="cat === 'job'">
            <select v-model="province" class="form-input" style="width:120px;" @change="onProvinceChange">
              <option value="">全部省份</option>
              <option v-for="r in filters.regions" :key="r.province" :value="r.province">{{ r.province }}</option>
            </select>
            <select v-model="city" class="form-input" style="width:110px;" @change="onCityChange" :disabled="!province && !cityOptions.length">
              <option value="">全部城市</option>
              <option v-for="c in cityOptions" :key="c.name" :value="c.name">{{ c.name }}<template v-if="c.job_count"> ({{ c.job_count }})</template></option>
            </select>
            <select v-model="district" class="form-input" style="width:120px;" @change="firstPage" :disabled="!city">
              <option value="">全部区县</option>
              <option v-for="d in districtOptions" :key="d" :value="d">{{ d }}</option>
            </select>
            <select v-model="category" class="form-input" style="width:120px;" @change="firstPage">
              <option value="">全部类别</option>
              <option v-for="c in filters.categories" :key="c" :value="c">{{ c }}</option>
            </select>
            <select v-model="salaryMin" class="form-input" style="width:130px;" @change="firstPage">
              <option :value="''">薪资不限</option>
              <option :value="10">10K 以上</option>
              <option :value="20">20K 以上</option>
              <option :value="30">30K 以上</option>
              <option :value="40">40K 以上</option>
            </select>
            <select v-model="sort" class="form-input" style="width:120px;" @change="firstPage">
              <option value="latest">最新发布</option>
              <option value="salary_desc">薪资优先</option>
            </select>
          </template>
          <button class="btn btn-sm" @click="firstPage">搜索</button>
        </div>
        <span class="toolbar-hint" v-if="profileHint">已结合你的画像「{{ profileHint }}」</span>
      </div>

      <div v-if="loading" class="empty-state">加载中…</div>
      <div v-else-if="!items.length" class="empty-state">暂无数据<br>数据仓库尚无相关记录，可待管理员采集入库后查看</div>

      <div v-else class="feed-list">
        <div v-for="it in items" :key="it.id" class="feed-item">
          <button
            class="feed-fav"
            :class="{ on: isFav(it.id) }"
            @click.stop="toggleFav(it.id)"
            :title="isFav(it.id) ? '取消收藏' : '收藏'"
          >{{ isFav(it.id) ? '★' : '☆' }}</button>
          <div class="feed-body" @click="openSource(it)">
            <div class="feed-item-title">{{ it.title }}</div>
            <div class="feed-item-summary">{{ summaryOf(it) }}</div>
            <div class="feed-item-meta">
              <span><span class="status-dot"></span>{{ it.source || (cat === 'job' ? it.company : '来源未知') }}</span>
              <span>{{ it.publish_date || '' }}</span>
              <template v-if="cat === 'job'">
                <span v-if="it.city" class="tag">{{ locationOf(it) }}</span>
                <span v-if="it.category" class="tag">{{ it.category }}</span>
                <span v-if="salaryOf(it)" class="tag">{{ salaryOf(it) }}</span>
              </template>
              <template v-else>
                <span v-for="t in (it.tags || []).slice(0,3)" :key="t" class="tag">{{ t }}</span>
              </template>
            </div>
          </div>
        </div>
      </div>

      <div v-if="items.length" class="row" style="justify-content:center;margin-top:20px;">
        <button class="btn btn-sm" :disabled="page <= 1" @click="changePage(-1)">上一页</button>
        <span class="muted" style="font-size:13px;">第 {{ page }} 页 · 共 {{ total }} 条</span>
        <button class="btn btn-sm" :disabled="page * pageSize >= total" @click="changePage(1)">下一页</button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import api from '../../api'
import { useAuthStore } from '../../stores/auth'

const authStore = useAuthStore()
const router = useRouter()

const overview = ref<any>({})
const cat = ref<'job' | 'article'>('job')
const items = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 10
const keyword = ref('')
const province = ref('')
const city = ref('')
const district = ref('')
const category = ref('')
const salaryMin = ref<number | ''>('')
const sort = ref('latest')
type RegionCity = { name: string; job_count: number; districts: string[] }
type Region = { province: string; cities: RegionCity[] }
const filters = ref<{ regions: Region[]; categories: string[] }>({ regions: [], categories: [] })

const cityOptions = computed(() => {
  if (!province.value) {
    return filters.value.regions.flatMap(r => r.cities)
  }
  return filters.value.regions.find(r => r.province === province.value)?.cities || []
})
const districtOptions = computed(() => {
  if (!city.value) return []
  const c = cityOptions.value.find(x => x.name === city.value)
  return c?.districts || []
})
const loading = ref(false)
const favIds = ref<Set<number>>(new Set())

const profileHint = computed(() => {
  const u: any = authStore.user || {}
  return [u.target_position, u.target_city].filter(Boolean).join(' · ')
})

function summaryOf(it: any) {
  if (cat.value === 'article') return it.summary || '（暂无摘要）'
  const parts = [it.education, it.experience].filter(Boolean).join(' / ')
  return parts || '点击查看岗位详情'
}
function locationOf(it: any) {
  if (it.district && it.city) return `${it.city} · ${it.district}`
  return it.city || ''
}
function salaryOf(it: any) {
  if (it.salary_min || it.salary_max) {
    const min = it.salary_min ? Math.round(it.salary_min) : ''
    const max = it.salary_max ? Math.round(it.salary_max) : ''
    return `${min}${min && max ? '-' : ''}${max}K`
  }
  return ''
}
function openSource(it: any) {
  if (cat.value === 'job') {
    router.push(`/jobs/${it.id}`)
  } else if (it.source_url) {
    window.open(it.source_url, '_blank')
  }
}

function isFav(id: number) {
  return favIds.value.has(id)
}

async function loadFavIds() {
  try {
    const res: any = await api.get('/api/v1/favorites/ids', { params: { target_type: cat.value } })
    favIds.value = new Set(res.data || [])
  } catch {
    favIds.value = new Set()
  }
}

async function toggleFav(id: number) {
  try {
    const res: any = await api.post('/api/v1/favorites/toggle', {
      target_type: cat.value,
      target_id: id,
    })
    if (res.code !== 200) return
    if (res.data?.favorited) favIds.value.add(id)
    else favIds.value.delete(id)
    favIds.value = new Set(favIds.value)
  } catch { /* ignore */ }
}

async function reload() {
  loading.value = true
  try {
    const path = cat.value === 'job' ? '/api/v1/portal/jobs' : '/api/v1/portal/articles'
    const params: any = { page: page.value, page_size: pageSize }
    if (keyword.value) params.keyword = keyword.value
    if (cat.value === 'job') {
      if (province.value) params.province = province.value
      if (city.value) params.city = city.value
      if (district.value) params.district = district.value
      if (category.value) params.category = category.value
      if (salaryMin.value !== '') params.salary_min = salaryMin.value
      params.sort = sort.value
    }
    const res: any = await api.get(path, { params })
    items.value = res.data?.items || []
    total.value = res.data?.total || 0
  } catch {
    items.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
  loadFavIds()
}

function firstPage() {
  page.value = 1
  reload()
}

function switchCat(c: 'job' | 'article') {
  cat.value = c
  page.value = 1
  keyword.value = ''
  province.value = ''
  city.value = ''
  district.value = ''
  category.value = ''
  salaryMin.value = ''
  sort.value = 'latest'
  reload()
}

function onProvinceChange() {
  city.value = ''
  district.value = ''
  firstPage()
}
function onCityChange() {
  district.value = ''
  firstPage()
}

async function fetchFilters() {
  try {
    const res: any = await api.get('/api/v1/portal/job-filters')
    filters.value = { regions: res.data?.regions || [], categories: res.data?.categories || [] }
  } catch { /* ignore */ }
}
function changePage(delta: number) {
  page.value += delta
  reload()
}

async function fetchOverview() {
  try {
    const res: any = await api.get('/api/v1/portal/overview')
    overview.value = res.data || {}
  } catch { overview.value = {} }
}

onMounted(() => {
  fetchOverview()
  fetchFilters()
  reload()
})
</script>
