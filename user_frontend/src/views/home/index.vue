<template>
  <div class="home-workspace">
    <section class="home-main">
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
          <div class="row" style="flex-wrap:nowrap;">
            <input v-model="keyword" class="form-input" style="width:240px;" placeholder="搜索关键词…" @keyup.enter="reload" />
            <input v-if="cat === 'job'" v-model="city" class="form-input" style="width:130px;" placeholder="城市" @keyup.enter="reload" />
            <button class="btn btn-sm" @click="reload">搜索</button>
          </div>
          <span class="toolbar-hint" v-if="profileHint">已结合你的画像「{{ profileHint }}」</span>
        </div>

        <div v-if="loading" class="empty-state">加载中…</div>
        <div v-else-if="!items.length" class="empty-state">暂无数据<br>数据仓库尚无相关记录，可待管理员采集入库后查看</div>

        <div v-else class="feed-list">
          <div v-for="it in items" :key="it.id" class="feed-item" @click="openSource(it)">
            <div class="feed-item-title">{{ it.title }}</div>
            <div class="feed-item-summary">{{ summaryOf(it) }}</div>
            <div class="feed-item-meta">
              <span><span class="status-dot"></span>{{ it.source || (cat === 'job' ? it.company : '来源未知') }}</span>
              <span>{{ it.publish_date || '' }}</span>
              <template v-if="cat === 'job'">
                <span v-if="it.city" class="tag">{{ it.city }}</span>
                <span v-if="it.category" class="tag">{{ it.category }}</span>
                <span v-if="salaryOf(it)" class="tag">{{ salaryOf(it) }}</span>
              </template>
              <template v-else>
                <span v-for="t in (it.tags || []).slice(0,3)" :key="t" class="tag">{{ t }}</span>
              </template>
            </div>
          </div>
        </div>

        <div v-if="items.length" class="row" style="justify-content:center;margin-top:20px;">
          <button class="btn btn-sm" :disabled="page <= 1" @click="changePage(-1)">上一页</button>
          <span class="muted" style="font-size:13px;">第 {{ page }} 页 · 共 {{ total }} 条</span>
          <button class="btn btn-sm" :disabled="page * pageSize >= total" @click="changePage(1)">下一页</button>
        </div>
      </div>
    </section>

    <aside class="card action-plan-card" aria-label="今日行动计划">
      <div class="action-plan-header">
        <span class="card-title">今日行动计划</span>
        <button class="btn btn-sm btn-primary" type="button" @click="regeneratePlan">AI 生成计划</button>
      </div>
      <div class="action-plan-scroll">
        <p>{{ planIntro }}</p>
        <div v-for="(step, idx) in actionPlan" :key="`${planSeed}-${idx}`" class="plan-step">
          <div class="plan-step-title">第{{ idx + 1 }}步：{{ step.title }}</div>
          <p><strong>目标：</strong>{{ step.goal }}</p>
          <p><strong>怎么做：</strong>{{ step.todo }}</p>
          <p><strong>完成标准：</strong>{{ step.done }}</p>
        </div>
      </div>
    </aside>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import api from '../../api'
import { useAuthStore } from '../../stores/auth'

const authStore = useAuthStore()

const overview = ref<any>({})
const cat = ref<'job' | 'article'>('job')
const items = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 10
const keyword = ref('')
const city = ref('')
const loading = ref(false)
const planSeed = ref(0)

const profileHint = computed(() => {
  const u: any = authStore.user || {}
  return [u.target_position, u.target_city].filter(Boolean).join(' · ')
})

const readinessScore = computed(() => {
  const u: any = authStore.user || {}
  const fields = [u.major, u.target_city, u.target_position, u.stage, ...(u.skills || [])]
  const filled = fields.filter(Boolean).length
  return Math.min(100, Math.max(35, 35 + filled * 8 + Math.min(overview.value.active_rooms || 0, 5)))
})

const planIntro = computed(() => {
  const u: any = authStore.user || {}
  const target = [u.target_position, u.target_city].filter(Boolean).join(' · ') || '目标岗位'
  return `你的求职准备度目前是${readinessScore.value}分，建议围绕「${target}」优先完成以下行动。`
})

const actionPlan = computed(() => {
  const u: any = authStore.user || {}
  const position = u.target_position || '目标岗位'
  const city = u.target_city || '目标城市'
  const skills = (u.skills || []).slice(0, 5).join('、') || '核心技能'
  const variants = [
    [
      {
        title: '补齐个人画像中的技能标签',
        goal: `让平台和推荐系统能准确识别你与${position}的匹配度。`,
        todo: `进入个人画像页面，补充${skills}等技能；如果已有技能，补充熟练度或项目场景。`,
        done: '技能标签不为空，且至少包含3个与目标岗位相关的关键词。'
      },
      {
        title: '优化一份简历并提升投递竞争力',
        goal: `让简历更贴近${position}岗位要求，减少被初筛淘汰的概率。`,
        todo: '打开简历优化顾问，按岗位 JD 调整项目经历、技术栈描述和成果数据。',
        done: '简历中明确标注目标岗位，并补充至少2条可量化项目成果。'
      },
      {
        title: `筛选${city}的高匹配岗位`,
        goal: '把收藏的岗位转化为实际投递，推进求职行动闭环。',
        todo: '在岗位信息中筛选城市和关键词，优先选择近期发布、技能匹配度高的岗位。',
        done: '完成至少1个岗位投递或加入1个相关讨论群。'
      }
    ],
    [
      {
        title: '复盘岗位要求',
        goal: `明确${position}常见能力门槛，避免盲目投递。`,
        todo: '查看岗位信息页中同类岗位，记录出现频率最高的技能和经验要求。',
        done: '整理出5个高频关键词，并同步到个人画像或简历。'
      },
      {
        title: '准备一段面试回答',
        goal: '提前沉淀项目表达，提升面试中的稳定发挥。',
        todo: '使用 STAR 结构写一段项目经历回答，突出问题、行动和结果。',
        done: '形成一段不少于150字的项目介绍，并能在2分钟内讲清楚。'
      },
      {
        title: '完成一次求职推进',
        goal: '把信息浏览转化为明确行动。',
        todo: `选择一个${city}相关岗位，完成收藏、投递或向讨论群发起咨询。`,
        done: '今天至少产生1条投递、咨询或简历优化记录。'
      }
    ]
  ]
  return variants[planSeed.value % variants.length]
})

function regeneratePlan() {
  planSeed.value += 1
}

function summaryOf(it: any) {
  if (cat.value === 'article') return it.summary || '（暂无摘要）'
  const parts = [it.education, it.experience].filter(Boolean).join(' / ')
  return parts || '点击查看岗位详情'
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
  if (it.source_url) window.open(it.source_url, '_blank')
}

async function reload() {
  loading.value = true
  try {
    const path = cat.value === 'job' ? '/api/v1/portal/jobs' : '/api/v1/portal/articles'
    const params: any = { page: page.value, page_size: pageSize }
    if (keyword.value) params.keyword = keyword.value
    if (cat.value === 'job' && city.value) params.city = city.value
    const res: any = await api.get(path, { params })
    items.value = res.data?.items || []
    total.value = res.data?.total || 0
  } catch {
    items.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function switchCat(c: 'job' | 'article') {
  cat.value = c
  page.value = 1
  keyword.value = ''
  city.value = ''
  reload()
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
  reload()
})
</script>

<style scoped>
.home-workspace {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 340px;
  gap: 24px;
  align-items: start;
}

.home-main {
  min-width: 0;
}

.action-plan-card {
  position: sticky;
  top: 24px;
  height: min(560px, calc(100vh - 96px));
  min-height: 360px;
  display: flex;
  flex-direction: column;
  padding: 24px;
  margin-bottom: 0;
  overflow: hidden;
}

.action-plan-header {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--border-light);
}

.action-plan-scroll {
  flex: 1 1 auto;
  min-height: 0;
  margin-top: 16px;
  padding-right: 10px;
  overflow-y: auto;
  overscroll-behavior: contain;
}

.action-plan-scroll::-webkit-scrollbar {
  width: 6px;
}

.action-plan-scroll::-webkit-scrollbar-thumb {
  background: var(--border-color);
}

.plan-step {
  padding-top: 16px;
  border-top: 1px solid var(--border-light);
}

.plan-step:first-of-type {
  border-top: none;
}

.plan-step-title {
  font-family: var(--font-serif);
  font-size: 15px;
  font-weight: 600;
  letter-spacing: 0.03em;
  margin-bottom: 8px;
}

.plan-step p {
  margin-bottom: 8px;
  font-size: 14px;
  line-height: 1.85;
}

@media (max-width: 1080px) {
  .home-workspace {
    grid-template-columns: 1fr;
  }

  .action-plan-card {
    position: static;
    height: 460px;
  }
}
</style>
