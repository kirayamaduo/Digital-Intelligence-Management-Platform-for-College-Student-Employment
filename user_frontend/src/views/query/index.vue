<template>
  <div>
    <section class="experience-hero">
      <div>
        <div class="hero-kicker">DATA COPILOT</div>
        <h2 class="hero-title">直接用中文问就业数据</h2>
        <p class="hero-copy">
          系统会把你的问题转换成只读查询，自动限制结果量，并给出 SQL、图表和解释。适合快速判断城市、岗位、薪资、政策资讯和采集趋势。
        </p>
        <div class="prompt-strip">
          <button v-for="s in samples" :key="s" class="prompt-chip" @click="question = s">⌁ {{ s }}</button>
        </div>
      </div>
      <div class="hero-panel">
        <div class="hero-panel-title">安全边界</div>
        <div class="check-list">
          <div class="check-row done"><span class="check-dot">✓</span><span>只读查询，不修改数据库</span></div>
          <div class="check-row done"><span class="check-dot">✓</span><span>自动 LIMIT，避免拖垮服务</span></div>
          <div class="check-row done"><span class="check-dot">✓</span><span>结果可回看，便于复盘</span></div>
        </div>
      </div>
    </section>

    <!-- 提问区 -->
    <div class="card">
      <div class="card-header">
        <span class="card-title">用自然语言查询就业数据</span>
        <span class="tag tag-info">Text-to-SQL</span>
      </div>
      <div class="row" style="flex-wrap:nowrap;">
        <input v-model="question" class="form-input" style="flex:1;" placeholder="例如：成都地区岗位的地域分布如何？" @keyup.enter="ask" />
        <button class="btn btn-primary" @click="ask" :disabled="loading">{{ loading ? '查询中…' : '提问' }}</button>
      </div>
      <div class="row" style="margin-top:14px;gap:8px;">
        <span class="toolbar-hint">试试：</span>
        <button v-for="s in samples" :key="s" class="prompt-chip" @click="question = s">{{ s }}</button>
      </div>
    </div>

    <div v-if="loading" class="card loading-stack">
      <div class="skeleton-line" style="width:45%;"></div>
      <div class="skeleton-card"></div>
      <div class="skeleton-line"></div>
    </div>

    <!-- 结果区 -->
    <div v-if="result" class="card">
      <div class="card-header">
        <span class="card-title">查询结果</span>
        <span class="tag tag-success">只读查询 · 已自动 LIMIT</span>
        <span v-if="result.query_mode" class="tag" :class="queryModeClass" style="margin-left:8px;">
          {{ queryModeLabel }}
        </span>
        <span v-if="result.match_mode === 'relaxed'" class="tag tag-warning" style="margin-left:8px;">近似匹配</span>
        <span v-if="result.replay" class="tag tag-warning" style="margin-left:8px;">历史回看 · 当时前 5 行预览</span>
      </div>

      <div v-if="result.match_note" class="notice info" style="margin-bottom:12px;">{{ result.match_note }}</div>

      <div class="sql-block">{{ result.generated_sql }}</div>
      <div class="ai-markdown" style="color:var(--text-primary);margin-bottom:12px;" v-html="renderAi(result.explanation || '')"></div>
      <div v-if="result.rag_hits?.length" class="knowledge-strip">
        <div class="knowledge-title">
          知识库补充
          <span v-if="result.rag_fallback_used" class="tag tag-warning">已启用 fallback</span>
        </div>
        <div class="knowledge-list">
          <div v-for="hit in result.rag_hits.slice(0, 3)" :key="hit.chunk_id || hit.title" class="knowledge-item">
            <strong>{{ hit.title || '知识片段' }}</strong>
            <span>{{ hit.source_type }} · {{ Math.round((hit.score || 0) * 100) }}%</span>
            <p>{{ (hit.content || '').slice(0, 120) }}</p>
          </div>
        </div>
      </div>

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
              <td v-for="c in result.columns" :key="c">{{ formatCell(r[c]) }}</td>
            </tr>
          </tbody>
        </table>
        <div v-else class="state-panel">
          <div class="state-icon">0</div>
          <div class="state-title">本次查询没有结果</div>
          <div class="state-copy">{{ emptyStateCopy }}</div>
          <div v-if="result.hints?.city_categories?.length" class="hint-grid">
            <div class="hint-title">{{ result.hints.city }} 样本中可用岗位类别：</div>
            <button
              v-for="c in result.hints.city_categories"
              :key="c.category"
              class="prompt-chip"
              @click="applyHint(`${result.hints.city}${c.category}岗位平均薪资是多少？`)"
            >{{ c.category }} ({{ c.count }})</button>
          </div>
          <div v-if="result.hints?.suggestions?.length" class="hint-grid" style="margin-top:12px;">
            <div class="hint-title">也可以试试：</div>
            <button v-for="s in result.hints.suggestions" :key="s" class="prompt-chip" @click="applyHint(s)">{{ s }}</button>
          </div>
        </div>
      </div>
    </div>

    <div v-if="error" class="notice danger">{{ error }}</div>

    <p class="muted" style="font-size:13px;margin-top:8px;">
      需要采集新网站？请前往 <router-link to="/profile">个人画像 → 帮助与反馈</router-link> 提交申请。
    </p>

    <!-- 历史 -->
    <div class="card">
      <div class="card-header"><span class="card-title">我的问数历史</span></div>
      <table class="data-table" v-if="logs.length">
        <thead><tr><th>时间</th><th>问题</th><th>结果</th></tr></thead>
        <tbody>
          <tr v-for="l in logs" :key="l.id" class="log-row" @click="openLog(l.id)" title="点击回看该次查询">
            <td class="muted">{{ formatTime(l.created_at) }}</td>
            <td>{{ l.question }}</td>
            <td><span class="tag" :class="l.status === 'success' ? 'tag-success' : 'tag-danger'">{{ l.status === 'success' ? '成功' : '失败' }}</span></td>
          </tr>
        </tbody>
      </table>
      <div v-else class="state-panel compact">
        <div class="state-icon">史</div>
        <div class="state-title">还没有问数记录</div>
        <div class="state-copy">问过的问题会保存在这里，点击历史记录可回看当时 SQL 和结果预览。</div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, nextTick, onMounted, onUnmounted, computed } from 'vue'
import * as echarts from 'echarts'
import api from '../../api'
import { chartBaseOption, chartColors } from '../../utils/chartTheme'
import { renderAiMarkdown } from '../../utils/markdown'

const samples = [
  '岗位的地域分布如何？',
  '最近一周的采集趋势怎样？',
  '薪资最高的岗位有哪些？',
  '成都软件开发岗位平均薪资是多少？',
  '成都各岗位类别数量分布',
]

const queryModeLabel = computed(() => {
  const mode = result.value?.query_mode
  if (mode === 'llm') return 'LLM Text-to-SQL'
  if (mode === 'template') return '模板查询'
  if (mode === 'relaxed') return '放宽重试'
  return '规则兜底'
})

const queryModeClass = computed(() => {
  const mode = result.value?.query_mode
  if (mode === 'llm') return 'tag-info'
  if (mode === 'template') return 'tag-success'
  return 'tag-warning'
})

const emptyStateCopy = computed(() => {
  if (result.value?.match_note) return result.value.match_note
  return '可以去掉城市、薪资或时间限制后再问一次，或换成“分布 / 趋势 / Top N”这类问题。'
})

function applyHint(text: string) {
  question.value = text
  ask()
}

const question = ref('')
const loading = ref(false)
const error = ref('')
const result = ref<any>(null)
const view = ref<'chart' | 'table'>('table')
const logs = ref<any[]>([])
const chartRef = ref<HTMLDivElement>()
let chart: echarts.ECharts | null = null

const canChart = ref(false)
function renderAi(text: string) { return renderAiMarkdown(text) }

/** 把对象 / 数组 / JSON 字符串等转成可读文本，避免表格里出现未解析的 JSON 描述字段 */
function objectToText(obj: any): string {
  if (Array.isArray(obj)) {
    return obj.map(x => (x && typeof x === 'object') ? objectToText(x) : String(x)).filter(Boolean).join('、')
  }
  if (obj && typeof obj === 'object') {
    return Object.entries(obj)
      .map(([k, v]) => `${k}：${(v && typeof v === 'object') ? objectToText(v) : v}`)
      .join('；')
  }
  return String(obj)
}
function formatCell(val: any): string {
  if (val === null || val === undefined || val === '') return '—'
  if (typeof val === 'object') return objectToText(val)
  if (typeof val === 'string') {
    const s = val.trim()
    if ((s.startsWith('{') && s.endsWith('}')) || (s.startsWith('[') && s.endsWith(']'))) {
      try { return objectToText(JSON.parse(s)) } catch { return val }
    }
  }
  return String(val)
}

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
  const numericKeys = columns.slice(1).filter((k: string) => typeof rows[0]?.[k] === 'number')
  const isCountKey = (k: string) => /count|数量|条数/i.test(k)
  const valueKeys = numericKeys.filter((k: string) => !isCountKey(k))
  const countKeys = numericKeys.filter((k: string) => isCountKey(k))
  // 当同时存在数值（如薪资）与计数列时，计数放次坐标轴，避免量级悬殊导致柱子过小
  const useDualAxis = valueKeys.length > 0 && countKeys.length > 0
  const seriesKeys = useDualAxis ? [...valueKeys, ...countKeys] : numericKeys
  const palette = [chartColors.vermilion, chartColors.sage, chartColors.info, chartColors.gold]
  const axisLabelStyle = { color: chartColors.textTertiary }
  const yAxes: any[] = [
    { type: 'value', name: useDualAxis ? '薪资(K)' : '', axisLine: { show: false }, splitLine: { lineStyle: { color: chartColors.borderLight } }, axisLabel: axisLabelStyle },
  ]
  if (useDualAxis) {
    yAxes.push({ type: 'value', name: '数量', axisLine: { show: false }, splitLine: { show: false }, axisLabel: axisLabelStyle })
  }
  if (!chart) chart = echarts.init(chartRef.value)
  chart.setOption({
    ...chartBaseOption(),
    legend: { data: seriesKeys, textStyle: { color: chartColors.textSecondary } },
    xAxis: { type: 'category', data: rows.map((r: any) => r[xKey]), axisLine: { lineStyle: { color: chartColors.border } }, axisLabel: axisLabelStyle },
    yAxis: yAxes,
    series: seriesKeys.map((k: string, i: number) => ({
      name: k,
      type: chart_type === 'bar' ? 'bar' : 'line',
      smooth: chart_type === 'line',
      yAxisIndex: useDualAxis && isCountKey(k) ? 1 : 0,
      data: rows.map((r: any) => r[k]),
      itemStyle: { color: palette[i % palette.length] },
      lineStyle: { color: palette[i % palette.length] },
      barWidth: '40%',
    })),
  }, true)
}

async function openLog(id: number) {
  error.value = ''
  try {
    const res: any = await api.get(`/api/v1/query/my-logs/${id}`)
    if (res.code !== 200) throw new Error(res.message || '记录不存在')
    const data = res.data
    if (data.status !== 'success') {
      result.value = null
      error.value = `该次查询当时执行失败：${data.error_message || '未知错误'}`
      return
    }
    result.value = data
    canChart.value = ['line', 'bar'].includes(data.chart_type) && (data.rows?.length > 0)
    view.value = canChart.value ? 'chart' : 'table'
    question.value = data.question
    await nextTick()
    if (canChart.value) renderChart()
    window.scrollTo({ top: 0, behavior: 'smooth' })
  } catch (e: any) {
    error.value = e?.message || '回看失败'
  }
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

onMounted(() => { fetchLogs() })
onUnmounted(() => chart?.dispose())
</script>

<style scoped>
.log-row { cursor: pointer; transition: background 0.15s; }
.log-row:hover { background: var(--bg-secondary, #f7f7f5); }
.hint-grid { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; align-items: center; }
.hint-title { width: 100%; font-size: 13px; color: var(--text-secondary, #666); }
.knowledge-strip {
  border: 1px solid var(--border-light, #ebe7df);
  background: var(--bg-secondary, #f7f7f5);
  padding: 12px;
  margin-bottom: 12px;
}
.knowledge-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 700;
  margin-bottom: 10px;
}
.knowledge-list {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.knowledge-item {
  background: var(--bg-primary, #fff);
  border: 1px solid var(--border-light, #ebe7df);
  padding: 10px;
  min-width: 0;
}
.knowledge-item strong {
  display: block;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.knowledge-item span {
  display: block;
  color: var(--text-tertiary, #888);
  font-size: 12px;
  margin: 4px 0;
}
.knowledge-item p {
  margin: 0;
  color: var(--text-secondary, #666);
  font-size: 13px;
  line-height: 1.6;
}
@media (max-width: 900px) {
  .knowledge-list { grid-template-columns: 1fr; }
}
</style>
