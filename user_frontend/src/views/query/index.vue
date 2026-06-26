<template>
  <div>
    <!-- 提问区 -->
    <div class="card">
      <div class="card-header"><span class="card-title">用自然语言查询就业数据</span></div>
      <div class="row" style="flex-wrap:nowrap;">
        <input v-model="question" class="form-input" style="flex:1;" placeholder="例如：成都地区岗位的地域分布如何？" @keyup.enter="ask" />
        <button class="btn btn-primary" @click="ask" :disabled="loading">{{ loading ? '查询中…' : '提问' }}</button>
      </div>
      <div class="row" style="margin-top:14px;gap:8px;">
        <span class="toolbar-hint">试试：</span>
        <span v-for="s in samples" :key="s" class="tag" style="cursor:pointer;" @click="question = s">{{ s }}</span>
      </div>
    </div>

    <!-- 结果区 -->
    <div v-if="result" class="card">
      <div class="card-header">
        <span class="card-title">查询结果</span>
        <span class="tag tag-success">只读查询 · 已自动 LIMIT</span>
      </div>

      <div class="sql-block">{{ result.generated_sql }}</div>
      <p style="color:var(--text-primary);">{{ result.explanation }}</p>

      <div class="feed-tabs" style="margin-top:8px;">
        <button class="feed-tab" :class="{ active: view === 'chart' }" @click="setView('chart')" v-if="canChart">图表</button>
        <button class="feed-tab" :class="{ active: view === 'table' }" @click="setView('table')">表格</button>
      </div>

      <div v-show="view === 'chart' && canChart" ref="chartRef" style="height:320px;"></div>

      <div v-show="view === 'table'">
        <table class="data-table" v-if="result.rows?.length">
          <thead><tr><th v-for="c in result.columns" :key="c">{{ c }}</th></tr></thead>
          <tbody>
            <tr v-for="(r, i) in result.rows" :key="i">
              <td v-for="c in result.columns" :key="c">{{ r[c] }}</td>
            </tr>
          </tbody>
        </table>
        <div v-else class="empty-state">本次查询无结果</div>
      </div>
    </div>

    <div v-if="error" class="card"><div class="empty-state" style="color:var(--danger);">{{ error }}</div></div>

    <!-- 申请爬取未收录网站 -->
    <div class="card">
      <div class="card-header"><span class="card-title">申请采集未收录网站</span><span class="tag tag-info">资料查询员处理</span></div>
      <p class="muted" style="margin-bottom:12px;font-size:13px;">提交一个公开网址，平台自动安全审核：通过则立即受控抓取入库，可疑则转人工复核。也可在讨论区 @资料查询员 直接发起。</p>
      <div class="row" style="flex-wrap:nowrap;">
        <input v-model="crawlUrl" class="form-input" style="flex:2;" placeholder="https://example.com/jobs" @keyup.enter="submitCrawl" />
        <input v-model="crawlReason" class="form-input" style="flex:1;" placeholder="用途（可选）" />
        <button class="btn btn-primary" @click="submitCrawl" :disabled="crawlLoading">{{ crawlLoading ? '提交中…' : '申请采集' }}</button>
      </div>
      <p v-if="crawlMsg" :style="{ color: crawlOk ? 'var(--success)' : 'var(--danger)' }" style="margin-top:10px;font-size:13px;">{{ crawlMsg }}</p>
      <table class="data-table" v-if="crawlRequests.length" style="margin-top:14px;">
        <thead><tr><th>网址</th><th>状态</th><th>说明</th></tr></thead>
        <tbody>
          <tr v-for="r in crawlRequests" :key="r.id">
            <td style="max-width:280px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{{ r.url }}</td>
            <td><span class="tag" :class="crawlTagClass(r.status)">{{ crawlStatusText(r.status) }}</span></td>
            <td class="muted" style="font-size:12px;">{{ r.result_summary || r.risk_note || '—' }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 历史 -->
    <div class="card">
      <div class="card-header"><span class="card-title">我的问数历史</span></div>
      <table class="data-table" v-if="logs.length">
        <thead><tr><th>时间</th><th>问题</th><th>结果</th></tr></thead>
        <tbody>
          <tr v-for="l in logs" :key="l.id">
            <td class="muted">{{ formatTime(l.created_at) }}</td>
            <td>{{ l.question }}</td>
            <td><span class="tag" :class="l.status === 'success' ? 'tag-success' : 'tag-danger'">{{ l.status === 'success' ? '成功' : '失败' }}</span></td>
          </tr>
        </tbody>
      </table>
      <div v-else class="empty-state">暂无问数记录</div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, nextTick, onMounted, onUnmounted } from 'vue'
import * as echarts from 'echarts'
import api from '../../api'
import { chartBaseOption, chartColors } from '../../utils/chartTheme'

const samples = [
  '岗位的地域分布如何？',
  '最近一周的采集趋势怎样？',
  '薪资最高的岗位有哪些？',
]

const question = ref('')
const loading = ref(false)
const error = ref('')
const result = ref<any>(null)
const view = ref<'chart' | 'table'>('table')
const logs = ref<any[]>([])
const chartRef = ref<HTMLDivElement>()
let chart: echarts.ECharts | null = null

const canChart = ref(false)

async function ask() {
  if (!question.value.trim()) return
  loading.value = true
  error.value = ''
  try {
    const res: any = await api.post('/api/v1/query', { question: question.value })
    if (res.code !== 200) throw new Error(res.message || '问数失败')
    result.value = res.data
    canChart.value = ['line', 'bar'].includes(res.data.chart_type) && (res.data.rows?.length > 0)
    view.value = canChart.value ? 'chart' : 'table'
    await nextTick()
    if (canChart.value) renderChart()
    fetchLogs()
  } catch (e: any) {
    result.value = null
    error.value = e?.message || '问数执行失败'
  } finally {
    loading.value = false
  }
}

function setView(v: 'chart' | 'table') {
  view.value = v
  if (v === 'chart' && chart) nextTick(() => chart?.resize())
}

function renderChart() {
  if (!chartRef.value || !result.value) return
  const { columns, rows, chart_type } = result.value
  const xKey = columns[0]
  const seriesKeys = columns.slice(1).filter((k: string) => typeof rows[0]?.[k] === 'number')
  const palette = [chartColors.vermilion, chartColors.sage, chartColors.info, chartColors.gold]
  if (!chart) chart = echarts.init(chartRef.value)
  chart.setOption({
    ...chartBaseOption(),
    legend: { data: seriesKeys, textStyle: { color: chartColors.textSecondary } },
    xAxis: { type: 'category', data: rows.map((r: any) => r[xKey]), axisLine: { lineStyle: { color: chartColors.border } }, axisLabel: { color: chartColors.textTertiary } },
    yAxis: { type: 'value', axisLine: { show: false }, splitLine: { lineStyle: { color: chartColors.borderLight } }, axisLabel: { color: chartColors.textTertiary } },
    series: seriesKeys.map((k: string, i: number) => ({
      name: k,
      type: chart_type === 'bar' ? 'bar' : 'line',
      smooth: chart_type === 'line',
      data: rows.map((r: any) => r[k]),
      itemStyle: { color: palette[i % palette.length] },
      lineStyle: { color: palette[i % palette.length] },
      barWidth: '40%',
    })),
  })
}

async function fetchLogs() {
  try {
    const res: any = await api.get('/api/v1/query/my-logs', { params: { page: 1, page_size: 10 } })
    logs.value = res.data?.items || []
  } catch { logs.value = [] }
}

function formatTime(t: string) {
  if (!t) return ''
  const d = new Date(t)
  return Number.isNaN(d.getTime()) ? t : d.toLocaleString('zh-CN', { hour12: false })
}

// ---- 按需采集 ----
const crawlUrl = ref('')
const crawlReason = ref('')
const crawlMsg = ref('')
const crawlOk = ref(false)
const crawlLoading = ref(false)
const crawlRequests = ref<any[]>([])

async function fetchCrawl() {
  try { const res: any = await api.get('/api/v1/portal/crawl-requests'); crawlRequests.value = res.data || [] }
  catch { crawlRequests.value = [] }
}
function crawlResultText(d: any) {
  if (d.status === 'done') return '采集完成：' + (d.summary || '')
  if (d.status === 'pending') return '已进入人工审核队列：' + (d.reason || '')
  if (d.status === 'rejected') return '未通过安全审核：' + (d.reason || '')
  if (d.status === 'failed') return '采集失败：' + (d.error || '')
  return '已受理'
}
function crawlStatusText(s: string) {
  return ({ pending: '待审核', approved: '已通过', rejected: '已拒绝', running: '采集中', done: '已完成', failed: '失败' } as any)[s] || s
}
function crawlTagClass(s: string) {
  if (s === 'done') return 'tag-success'
  if (s === 'rejected' || s === 'failed') return 'tag-danger'
  if (s === 'pending') return 'tag-warning'
  return 'tag-info'
}
async function submitCrawl() {
  if (!crawlUrl.value.trim()) return
  crawlLoading.value = true; crawlMsg.value = ''
  try {
    const res: any = await api.post('/api/v1/portal/crawl-requests', { url: crawlUrl.value.trim(), reason: crawlReason.value.trim(), origin: 'query' })
    const d = res.data || {}
    crawlOk.value = ['done', 'approved', 'pending'].includes(d.status)
    crawlMsg.value = crawlResultText(d)
    crawlUrl.value = ''; crawlReason.value = ''
    fetchCrawl()
  } catch { crawlOk.value = false; crawlMsg.value = '提交失败，请稍后重试' }
  finally { crawlLoading.value = false }
}

onMounted(() => { fetchLogs(); fetchCrawl() })
onUnmounted(() => chart?.dispose())
</script>
