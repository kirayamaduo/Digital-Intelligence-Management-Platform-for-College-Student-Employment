<template>
  <div class="operations-page">
    <section class="summary-grid">
      <div v-for="item in summaryCards" :key="item.label" class="card metric-card">
        <div class="metric-value">{{ item.value }}</div>
        <div class="metric-label">{{ item.label }}</div>
        <div class="metric-note">{{ item.note }}</div>
      </div>
    </section>

    <section class="ops-layout">
      <div class="card">
        <div class="card-header">
          <span class="card-title">学生求职漏斗</span>
          <span class="tag tag-info">独立学生数 · 画像 → Offer</span>
        </div>
        <div ref="funnelRef" class="chart-box"></div>
      </div>
      <div class="card">
        <div class="card-header">
          <span class="card-title">岗位技能供需 / 缺口</span>
          <span class="tag tag-info">需求 vs 学生供给 · 分析 {{ insights.analyzed_jobs || 0 }} 岗位</span>
        </div>
        <div ref="skillRef" class="chart-box"></div>
      </div>
    </section>

    <section class="card">
      <div class="card-header">
        <span class="card-title">业务闭环健康度</span>
        <button class="btn btn-sm" @click="fetchData" :disabled="loading">{{ loading ? '刷新中...' : '刷新' }}</button>
      </div>
      <div class="health-grid">
        <div v-for="item in health" :key="item.name" class="health-item" :class="item.status">
          <div class="health-top">
            <strong>{{ item.name }}</strong>
            <span>{{ statusText(item.status) }}</span>
          </div>
          <p>{{ item.summary }}</p>
          <small>{{ item.hint }}</small>
        </div>
      </div>
    </section>

    <section class="ops-layout">
      <div class="card">
        <div class="card-header"><span class="card-title">最近用户行为</span></div>
        <table class="data-table compact-table">
          <thead><tr><th>用户</th><th>事件</th><th>来源</th><th>状态</th></tr></thead>
          <tbody>
            <tr v-for="row in recent.events" :key="row.id">
              <td>{{ row.user }}</td>
              <td>
                <strong>{{ eventName(row.event_type) }}</strong>
                <div class="muted">{{ row.content || '-' }}</div>
              </td>
              <td>{{ row.source || '-' }}</td>
              <td><span class="tag">{{ row.processed ? '已入画像' : row.process_error ? '异常' : '待处理' }}</span></td>
            </tr>
            <tr v-if="!recent.events.length"><td colspan="4" class="empty-cell">暂无用户行为事件</td></tr>
          </tbody>
        </table>
      </div>

      <div class="card">
        <div class="card-header"><span class="card-title">最近工作流运行</span></div>
        <table class="data-table compact-table">
          <thead><tr><th>工作流</th><th>用户</th><th>触发</th><th>状态</th></tr></thead>
          <tbody>
            <tr v-for="row in recent.workflow_runs" :key="row.id">
              <td>
                <strong>{{ row.workflow }}</strong>
                <div class="muted">{{ row.workflow_code }}</div>
              </td>
              <td>{{ row.user || '-' }}</td>
              <td>{{ row.trigger_mode }}</td>
              <td><span class="tag">{{ row.status }}</span></td>
            </tr>
            <tr v-if="!recent.workflow_runs.length"><td colspan="4" class="empty-cell">暂无工作流运行</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="ops-layout">
      <div class="card">
        <div class="card-header"><span class="card-title">最近投递</span></div>
        <table class="data-table compact-table">
          <thead><tr><th>用户</th><th>岗位</th><th>状态</th><th>简历</th></tr></thead>
          <tbody>
            <tr v-for="row in recent.applications" :key="row.id">
              <td>{{ row.user }}</td>
              <td>
                <strong>{{ row.job }}</strong>
                <div class="muted">{{ [row.company, row.city].filter(Boolean).join(' · ') || '-' }}</div>
              </td>
              <td><span class="tag">{{ applicationStatus(row.status) }}</span></td>
              <td>{{ row.resume || '-' }}</td>
            </tr>
            <tr v-if="!recent.applications.length"><td colspan="4" class="empty-cell">暂无投递记录</td></tr>
          </tbody>
        </table>
      </div>

      <div class="card">
        <div class="card-header"><span class="card-title">用户采集请求</span></div>
        <table class="data-table compact-table">
          <thead><tr><th>用户</th><th>网站</th><th>状态</th><th>风险</th></tr></thead>
          <tbody>
            <tr v-for="row in recent.crawl_requests" :key="row.id">
              <td>{{ row.user }}</td>
              <td>
                <a :href="row.url" target="_blank" rel="noreferrer">{{ shortUrl(row.url) }}</a>
                <div class="muted">{{ row.reason || row.result_summary || '-' }}</div>
              </td>
              <td><span class="tag">{{ row.status }}</span></td>
              <td>{{ row.risk_level || '-' }}</td>
            </tr>
            <tr v-if="!recent.crawl_requests.length"><td colspan="4" class="empty-cell">暂无采集请求</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="ops-layout">
      <div class="card">
        <div class="card-header"><span class="card-title">面试与测评</span></div>
        <div class="split-list">
          <div>
            <h4>最近面试</h4>
            <div v-for="row in recent.interviews" :key="row.id" class="list-row">
              <strong>{{ row.user }}</strong>
              <span>{{ row.target_position || '未填写岗位' }} · {{ row.status }} · {{ row.score ?? '-' }} 分</span>
            </div>
            <div v-if="!recent.interviews.length" class="empty-cell">暂无面试记录</div>
          </div>
          <div>
            <h4>最近测评</h4>
            <div v-for="row in recent.assessments" :key="row.id" class="list-row">
              <strong>{{ row.user }}</strong>
              <span>{{ directionText(row.directions) }}</span>
            </div>
            <div v-if="!recent.assessments.length" class="empty-cell">暂无测评记录</div>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-header"><span class="card-title">用户反馈</span></div>
        <div v-for="row in recent.feedback" :key="row.id" class="feedback-row">
          <div>
            <strong>{{ row.user }}</strong>
            <span class="tag">{{ feedbackCategory(row.category) }}</span>
          </div>
          <p>{{ row.content }}</p>
        </div>
        <div v-if="!recent.feedback.length" class="empty-cell">暂无反馈</div>
      </div>
    </section>

    <section class="card">
      <div class="card-header"><span class="card-title">闭环数据分布</span></div>
      <div class="breakdown-grid">
        <div>
          <h4>投递状态</h4>
          <div v-for="row in breakdowns.applications" :key="row.name" class="bar-row">
            <span>{{ applicationStatus(row.name) }}</span><strong>{{ row.count }}</strong>
          </div>
        </div>
        <div>
          <h4>收藏类型</h4>
          <div v-for="row in breakdowns.favorites" :key="row.name" class="bar-row">
            <span>{{ row.name === 'job' ? '岗位' : '资讯' }}</span><strong>{{ row.count }}</strong>
          </div>
        </div>
        <div>
          <h4>画像事件</h4>
          <div v-for="row in breakdowns.events" :key="row.name" class="bar-row">
            <span>{{ row.name }}</span><strong>{{ row.count }}</strong>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, nextTick, ref } from 'vue'
import * as echarts from 'echarts'
import api from '../../api'
import { chartColors } from '../../utils/chartTheme'

const loading = ref(false)
const summary = ref<any>({})
const insights = ref<any>({ seeker_funnel: [], application_pipeline: [], skill_supply_demand: [], analyzed_jobs: 0 })
const funnelRef = ref<HTMLElement | null>(null)
const skillRef = ref<HTMLElement | null>(null)
let funnelChart: echarts.ECharts | null = null
let skillChart: echarts.ECharts | null = null
const breakdowns = ref<any>({ applications: [], favorites: [], events: [] })
const health = ref<any[]>([])
const recent = ref<any>({
  applications: [],
  feedback: [],
  crawl_requests: [],
  interviews: [],
  assessments: [],
  events: [],
  workflow_runs: [],
})

const summaryCards = computed(() => [
  { label: '画像覆盖', value: `${summary.value.profile_coverage ?? 0}%`, note: `${summary.value.profiled_users ?? 0}/${summary.value.total_users ?? 0} 位用户` },
  { label: '简历/优化', value: `${summary.value.resumes ?? 0}/${summary.value.optimized_resumes ?? 0}`, note: '总简历 / 已优化' },
  { label: '投递记录', value: summary.value.applications ?? 0, note: '岗位申请闭环' },
  { label: '面试测评', value: `${summary.value.interviews ?? 0}/${summary.value.assessments ?? 0}`, note: '面试 / 测评' },
  { label: 'RAG 覆盖', value: `${summary.value.knowledge_coverage ?? 0}%`, note: '知识块向量化' },
  { label: '待处理', value: (summary.value.pending_crawls ?? 0) + (summary.value.errored_events ?? 0), note: '采集请求 + 画像异常' },
])

async function fetchData() {
  loading.value = true
  try {
    const res: any = await api.get('/api/v1/admin/user-operations')
    const d = res.data || res || {}
    summary.value = d.summary || {}
    breakdowns.value = d.breakdowns || { applications: [], favorites: [], events: [] }
    health.value = d.health || []
    recent.value = d.recent || recent.value
  } finally {
    loading.value = false
  }
  await fetchInsights()
}

async function fetchInsights() {
  try {
    const res: any = await api.get('/api/v1/admin/talent-insights')
    insights.value = res.data || res || insights.value
    await nextTick()
    renderCharts()
  } catch { /* ignore */ }
}

function renderCharts() {
  const funnel = insights.value.seeker_funnel || []
  if (funnelRef.value && funnel.length) {
    funnelChart = funnelChart || echarts.init(funnelRef.value)
    funnelChart.setOption({
      tooltip: { trigger: 'item', formatter: '{b}: {c} 人' },
      series: [{
        type: 'funnel', top: 10, bottom: 10, left: '5%', width: '90%',
        minSize: '20%', sort: 'descending', gap: 2,
        label: { show: true, position: 'inside', formatter: '{b} {c}' },
        itemStyle: { borderColor: '#fff', borderWidth: 1 },
        color: [chartColors.vermilion, chartColors.gold, chartColors.info, chartColors.sage, chartColors.success],
        data: funnel.map((x: any) => ({ name: x.name, value: x.value })),
      }],
    })
  }

  const skills = insights.value.skill_supply_demand || []
  if (skillRef.value && skills.length) {
    skillChart = skillChart || echarts.init(skillRef.value)
    const names = skills.map((x: any) => x.skill)
    skillChart.setOption({
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      legend: { data: ['岗位需求', '学生具备'], top: 0, textStyle: { color: chartColors.textSecondary } },
      grid: { left: '3%', right: '4%', bottom: '3%', top: 36, containLabel: true },
      xAxis: { type: 'value', axisLabel: { color: chartColors.textTertiary } },
      yAxis: {
        type: 'category', data: names, inverse: true,
        axisLabel: { color: chartColors.textSecondary },
      },
      series: [
        { name: '岗位需求', type: 'bar', data: skills.map((x: any) => x.demand), color: chartColors.vermilion, barGap: 0 },
        { name: '学生具备', type: 'bar', data: skills.map((x: any) => x.supply), color: chartColors.sage },
      ],
    })
  }
}

function resizeCharts() {
  funnelChart?.resize()
  skillChart?.resize()
}

function statusText(status: string) {
  return status === 'healthy' ? '正常' : status === 'warning' ? '需关注' : '暂无数据'
}
function applicationStatus(status: string) {
  const map: Record<string, string> = { saved: '已保存', applied: '已投递', written_test: '笔试', interview: '面试', offer: 'Offer', rejected: '未通过' }
  return map[status] || status || '-'
}
function feedbackCategory(category: string) {
  const map: Record<string, string> = { general: '反馈', bug: '问题', feature: '建议' }
  return map[category] || category || '反馈'
}
function shortUrl(url: string) {
  if (!url) return '-'
  return url.replace(/^https?:\/\//, '').slice(0, 42)
}
function directionText(items: any[]) {
  if (!Array.isArray(items) || !items.length) return '暂无方向'
  return items.map((x: any) => x.name || x.title || x.key || x).slice(0, 3).join(' · ')
}
function eventName(type: string) {
  const map: Record<string, string> = {
    chat_message: '聊天',
    agent_talk: '数字员工',
    profile_update: '资料更新',
    resume_upload: '简历',
    search_query: '搜索',
    data_query: '问数',
    job_search: '岗位搜索',
    article_search: '资讯搜索',
    job_view: '查看岗位',
    article_view: '查看资讯',
    job_favorite: '收藏岗位',
    job_apply_click: '投递',
    career_assessment: '职业测评',
    interview_start: '模拟面试',
    interview_report: '面试报告',
  }
  return map[type] || type || '-'
}

onMounted(() => {
  fetchData()
  window.addEventListener('resize', resizeCharts)
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', resizeCharts)
  funnelChart?.dispose()
  skillChart?.dispose()
})
</script>

<style scoped>
.operations-page { display: flex; flex-direction: column; gap: 20px; }
.chart-box { width: 100%; height: 320px; }
.summary-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 14px;
}
.metric-card { padding: 18px; }
.metric-value { font-size: 24px; font-weight: 700; color: var(--text-primary); }
.metric-label { margin-top: 4px; font-weight: 600; }
.metric-note { margin-top: 6px; color: var(--text-tertiary); font-size: 12px; }
.health-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 12px;
}
.health-item {
  border: 1px solid var(--border-light);
  padding: 14px;
  background: var(--bg-secondary);
}
.health-item.healthy { border-left: 3px solid var(--success); }
.health-item.warning { border-left: 3px solid var(--accent-vermilion); }
.health-item.empty { border-left: 3px solid var(--text-tertiary); }
.health-top { display: flex; justify-content: space-between; gap: 12px; }
.health-top span { color: var(--text-tertiary); font-size: 12px; }
.health-item p { margin: 8px 0 4px; }
.health-item small { color: var(--text-tertiary); line-height: 1.5; }
.ops-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 20px;
}
.compact-table td, .compact-table th { vertical-align: top; }
.muted { color: var(--text-tertiary); font-size: 12px; margin-top: 3px; }
.empty-cell { text-align: center; color: var(--text-tertiary); padding: 20px; }
.split-list {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 20px;
}
h4 { margin: 0 0 10px; font-size: 14px; }
.list-row, .feedback-row {
  border-bottom: 1px solid var(--border-light);
  padding: 9px 0;
}
.list-row strong { display: block; }
.list-row span { color: var(--text-secondary); font-size: 13px; }
.feedback-row div { display: flex; gap: 8px; align-items: center; }
.feedback-row p { margin: 6px 0 0; color: var(--text-secondary); line-height: 1.6; }
.breakdown-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 24px;
}
.bar-row {
  display: flex;
  justify-content: space-between;
  border-bottom: 1px solid var(--border-light);
  padding: 8px 0;
  color: var(--text-secondary);
}
@media (max-width: 1000px) {
  .ops-layout, .split-list, .breakdown-grid { grid-template-columns: 1fr; }
}
</style>
