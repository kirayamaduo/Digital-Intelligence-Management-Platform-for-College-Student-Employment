<template>
  <div class="dashboard-page page-container">
    <section class="overview-hero">
      <div>
        <p class="eyebrow">运营驾驶舱</p>
        <h2>就业数据与 AI 中台总览</h2>
        <p class="hero-copy">从数据采集、清洗入库、画像加工、知识库向量化到用户触达，集中查看业务闭环是否顺畅。</p>
      </div>
      <div class="hero-health">
        <span class="health-dot" :class="overallHealth"></span>
        <strong>{{ overallHealthText }}</strong>
        <small>{{ healthNote }}</small>
      </div>
    </section>

    <section class="metric-grid">
      <div v-for="item in primaryMetrics" :key="item.label" class="metric-card">
        <span>{{ item.label }}</span>
        <strong>{{ item.value }}</strong>
        <small>{{ item.note }}</small>
      </div>
    </section>
    <p v-if="statsError" class="stats-error">{{ statsError }}</p>

    <section class="dashboard-layout">
      <div class="left-column">
        <div class="card loop-card">
          <div class="card-header">
            <span class="card-title">业务闭环</span>
            <button class="btn btn-sm" @click="refreshAll">刷新</button>
          </div>
          <div class="loop-list">
            <div v-for="step in loopSteps" :key="step.title" class="loop-item">
              <div class="loop-icon" :class="step.status"></div>
              <div>
                <strong>{{ step.title }}</strong>
                <p>{{ step.desc }}</p>
              </div>
              <span>{{ step.value }}</span>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <span class="card-title">近 30 天采集运行</span>
            <span class="muted">成功 / 失败</span>
          </div>
          <div ref="trendChartRef" class="chart-md"></div>
        </div>
      </div>

      <div class="right-column">
        <div class="card">
          <div class="card-header">
            <span class="card-title">AI 基础设施</span>
            <span class="status-pill" :class="infraStatus">{{ infraStatusText }}</span>
          </div>
          <div class="infra-grid">
            <div>
              <span>知识库覆盖</span>
              <strong>{{ knowledgeCoverage }}%</strong>
              <small>{{ knowledgeVectorsText }}</small>
            </div>
            <div>
              <span>画像事件</span>
              <strong>{{ personaProcessedText }}</strong>
              <small>{{ personaPendingText }}</small>
            </div>
            <div>
              <span>通用向量</span>
              <strong>{{ vectorDb.total_records ?? 0 }}</strong>
              <small>{{ vectorHealthText }}</small>
            </div>
          </div>
        </div>

        <div class="card vector-card">
          <div class="card-header">
            <span class="card-title">向量数据库星球</span>
            <span class="muted">{{ vectorCloudSummary }}</span>
          </div>
          <div
            ref="vectorSphereRef"
            class="vector-sphere-wrap"
            :class="{ dragging: isSphereDragging }"
            @pointerdown="handleSpherePointerDown"
            @pointermove="handleSpherePointerMove"
            @pointerup="handleSpherePointerUp"
            @pointercancel="handleSpherePointerUp"
            @pointerleave="handleSpherePointerLeave"
          >
            <canvas ref="vectorCanvasRef" class="vector-sphere"></canvas>
            <div class="sphere-core">
              <strong>{{ vectorCloud.summary?.points ?? 0 }}</strong>
              <span>Vector Nodes</span>
            </div>
            <div v-if="hoveredNode" class="sphere-tooltip" :style="{ left: `${hoveredNode.screenX + 12}px`, top: `${hoveredNode.screenY + 12}px` }">
              <strong>{{ hoveredNode.label }}</strong>
              <span>{{ hoveredNode.kind }} · dim {{ hoveredNode.dim || '-' }}</span>
            </div>
          </div>
          <div class="legend-row">
            <span v-for="item in vectorLegend" :key="item.kind">
              <i :style="{ background: colorForKind(item.kind) }"></i>{{ item.kind }} {{ item.count }}
            </span>
          </div>
        </div>
      </div>
    </section>

    <section class="lower-grid">
      <div class="card">
        <div class="card-header">
          <span class="card-title">岗位地域分布</span>
          <span class="muted">DWD 明细层</span>
        </div>
        <div ref="locationChartRef" class="chart-md"></div>
      </div>

      <div class="card broadcast-card">
        <div class="card-header">
          <span class="card-title">发布全站公告</span>
          <span class="muted">站内消息</span>
        </div>
        <div class="broadcast-form">
          <input v-model="bc.title" class="form-input" placeholder="公告标题" />
          <input v-model="bc.link" class="form-input" placeholder="跳转路径（可选），如 /home" />
          <textarea v-model="bc.content" class="form-input" rows="3" placeholder="公告内容（可选）"></textarea>
          <button class="btn btn-primary" @click="sendBroadcast" :disabled="bcLoading || !bc.title.trim()">
            {{ bcLoading ? '发送中…' : '发布公告' }}
          </button>
          <p v-if="bcMsg" :class="bcOk ? 'msg-ok' : 'msg-error'">{{ bcMsg }}</p>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import * as echarts from 'echarts'
import api from '../../api'
import { chartColors, chartPalette } from '../../utils/chartTheme'

type Metric = { label: string; value: string | number; note: string }

const dashboardStats = ref<any>({})
const workflowStatus = ref<any>({ persona: {}, knowledge: {}, vector_db: {} })
const vectorCloud = ref<any>({ points: [], summary: { by_kind: [] } })
const statsError = ref('')

const trendChartRef = ref<HTMLDivElement>()
const locationChartRef = ref<HTMLDivElement>()
const vectorSphereRef = ref<HTMLDivElement>()
const vectorCanvasRef = ref<HTMLCanvasElement>()
let trendChart: echarts.ECharts | null = null
let locationChart: echarts.ECharts | null = null
let sphereFrame = 0
let sphereAngle = 0
let sphereTilt = -0.22
let dragLastX = 0
let dragLastY = 0

type SphereNode = {
  theta: number
  phi: number
  radiusJitter: number
  kind: string
  label: string
  dim: number
  screenX?: number
  screenY?: number
  depth?: number
}

const sphereNodes = ref<SphereNode[]>([])
const hoveredNode = ref<SphereNode | null>(null)
const isSphereDragging = ref(false)

const knowledge = computed(() => workflowStatus.value.knowledge || {})
const vectorDb = computed(() => workflowStatus.value.vector_db || {})
const persona = computed(() => workflowStatus.value.persona || {})

const knowledgeCoverage = computed(() => Number(knowledge.value.coverage_percent || 0).toFixed(1))
const knowledgeVectorsText = computed(() => `${knowledge.value.total_vectors ?? 0}/${knowledge.value.total_chunks ?? 0} 个知识块`)
const personaProcessedText = computed(() => `${persona.value.processed_events ?? 0}/${persona.value.total_events ?? 0}`)
const personaPendingText = computed(() => `待处理 ${persona.value.pending_events ?? 0}，失败 ${persona.value.failed_events ?? 0}`)
const vectorHealthText = computed(() => `空向量 ${vectorDb.value.empty_records ?? 0}，维度 ${vectorDb.value.expected_hash_dim ?? '-'}`)

const infraStatus = computed(() => {
  if (knowledge.value.health === 'healthy' && vectorDb.value.health === 'healthy') return 'healthy'
  if (knowledge.value.health === 'empty' && vectorDb.value.health === 'empty') return 'empty'
  return 'warning'
})
const infraStatusText = computed(() => ({ healthy: '运行正常', warning: '需要关注', empty: '暂无索引' } as any)[infraStatus.value])
const overallHealth = computed(() => infraStatus.value)
const overallHealthText = computed(() => infraStatusText.value)
const healthNote = computed(() => {
  if (infraStatus.value === 'healthy') return '画像、知识库与向量索引均有可用数据'
  if (infraStatus.value === 'empty') return '还没有形成可用 AI 索引'
  return '存在待向量化或空向量记录'
})

const primaryMetrics = computed<Metric[]>(() => [
  { label: '用户规模', value: dashboardStats.value.total_users ?? '-', note: `今日活跃 ${dashboardStats.value.active_users_today ?? 0}` },
  { label: '岗位明细', value: dashboardStats.value.total_jobs ?? '-', note: '清洗后 DWD 岗位' },
  { label: '政策资讯', value: dashboardStats.value.total_articles ?? '-', note: '可进入知识库' },
  { label: '数字员工', value: dashboardStats.value.total_agents ?? '-', note: '可绑定工作流' },
])

const loopSteps = computed(() => [
  {
    title: '采集到仓库',
    desc: `${dashboardStats.value.active_collections ?? 0} 个启用数据源，岗位与政策分流入库`,
    value: `${dashboardStats.value.total_jobs ?? 0} 岗位`,
    status: (dashboardStats.value.total_jobs || 0) > 0 ? 'healthy' : 'empty',
  },
  {
    title: '用户行为到画像',
    desc: '聊天、问数、搜索等事件进入画像处理队列',
    value: personaProcessedText.value,
    status: (persona.value.pending_events || 0) ? 'warning' : ((persona.value.total_events || 0) ? 'healthy' : 'empty'),
  },
  {
    title: '知识库到 RAG',
    desc: '政策、岗位、原始记录切片并生成向量',
    value: `${knowledgeCoverage.value}%`,
    status: knowledge.value.health || 'empty',
  },
  {
    title: '触达与治理',
    desc: '消息、审核、公告与运营动作形成反馈',
    value: `${dashboardStats.value.pending_moderation ?? 0} 待审`,
    status: (dashboardStats.value.pending_moderation || 0) ? 'warning' : 'healthy',
  },
])

const vectorLegend = computed(() => vectorCloud.value.summary?.by_kind || [])
const vectorCloudSummary = computed(() => `${vectorCloud.value.summary?.points ?? 0} 个采样点`)

function colorForKind(kind: string) {
  const palette = chartPalette()
  let hash = 0
  for (const ch of kind) hash += ch.charCodeAt(0)
  return palette[hash % palette.length]
}

function hashText(text: string) {
  let hash = 2166136261
  for (let i = 0; i < text.length; i++) {
    hash ^= text.charCodeAt(i)
    hash += (hash << 1) + (hash << 4) + (hash << 7) + (hash << 8) + (hash << 24)
  }
  return Math.abs(hash >>> 0)
}

function baseAxis() {
  return {
    axisLine: { lineStyle: { color: chartColors.border } },
    axisTick: { show: false },
    axisLabel: { color: chartColors.textTertiary },
    splitLine: { lineStyle: { color: chartColors.borderLight } },
  }
}

function renderTrend(rows: any[] = []) {
  if (!trendChartRef.value) return
  if (!trendChart) trendChart = echarts.init(trendChartRef.value)
  trendChart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: ['成功', '失败'], textStyle: { color: chartColors.textSecondary } },
    grid: { left: 32, right: 20, top: 42, bottom: 28, containLabel: true },
    xAxis: { type: 'category', data: rows.map((d) => d.date?.slice(5) || d.date), ...baseAxis() },
    yAxis: { type: 'value', ...baseAxis() },
    series: [
      { name: '成功', data: rows.map((d) => d.success || 0), type: 'line', smooth: true, symbolSize: 5, lineStyle: { color: chartColors.success }, itemStyle: { color: chartColors.success } },
      { name: '失败', data: rows.map((d) => d.fail || 0), type: 'line', smooth: true, symbolSize: 5, lineStyle: { color: chartColors.vermilion }, itemStyle: { color: chartColors.vermilion } },
    ],
  }, true)
}

function renderLocation(rows: any[] = []) {
  if (!locationChartRef.value) return
  if (!locationChart) locationChart = echarts.init(locationChartRef.value)
  locationChart.setOption({
    tooltip: { trigger: 'axis' },
    grid: { left: 32, right: 16, top: 24, bottom: 30, containLabel: true },
    xAxis: { type: 'category', data: rows.map((d) => d.city), ...baseAxis() },
    yAxis: { type: 'value', ...baseAxis() },
    series: [{ type: 'bar', data: rows.map((d) => d.count || 0), itemStyle: { color: chartColors.info }, barWidth: '44%' }],
  }, true)
}

function buildSphereNodes() {
  const points = vectorCloud.value.points || []
  const count = Math.max(points.length, 1)
  const golden = Math.PI * (3 - Math.sqrt(5))
  sphereNodes.value = points.map((p: any, index: number) => {
    const seed = hashText(`${p.kind}-${p.label}-${index}`)
    const y = 1 - (index / Math.max(count - 1, 1)) * 2
    const radiusAtY = Math.sqrt(Math.max(0, 1 - y * y))
    return {
      theta: index * golden + (seed % 97) / 97,
      phi: Math.acos(y),
      radiusJitter: 0.92 + (seed % 17) / 100,
      kind: p.kind || 'vector',
      label: p.label || `${p.kind || 'vector'} #${index + 1}`,
      dim: p.dim || 0,
      screenX: 0,
      screenY: 0,
      depth: 0,
    }
  })
}

function drawSphere() {
  const canvas = vectorCanvasRef.value
  const wrap = vectorSphereRef.value
  if (!canvas || !wrap) return
  const rect = wrap.getBoundingClientRect()
  const dpr = window.devicePixelRatio || 1
  const width = Math.max(320, rect.width)
  const height = Math.max(320, rect.height)
  if (canvas.width !== Math.floor(width * dpr) || canvas.height !== Math.floor(height * dpr)) {
    canvas.width = Math.floor(width * dpr)
    canvas.height = Math.floor(height * dpr)
    canvas.style.width = `${width}px`
    canvas.style.height = `${height}px`
  }
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, width, height)

  const cx = width / 2
  const cy = height / 2
  const radius = Math.min(width, height) * 0.38
  const angleY = sphereAngle
  const angleX = sphereTilt
  const cosY = Math.cos(angleY)
  const sinY = Math.sin(angleY)
  const cosX = Math.cos(angleX)
  const sinX = Math.sin(angleX)

  const gradient = ctx.createRadialGradient(cx - radius * 0.35, cy - radius * 0.35, radius * 0.05, cx, cy, radius * 1.08)
  gradient.addColorStop(0, 'rgba(255,255,255,0.86)')
  gradient.addColorStop(0.62, 'rgba(123,141,110,0.08)')
  gradient.addColorStop(1, 'rgba(44,43,41,0.05)')
  ctx.fillStyle = gradient
  ctx.beginPath()
  ctx.arc(cx, cy, radius * 1.02, 0, Math.PI * 2)
  ctx.fill()
  ctx.strokeStyle = 'rgba(90,89,86,0.22)'
  ctx.lineWidth = 1
  ctx.stroke()

  const projected = sphereNodes.value.map((node) => {
    const r = radius * node.radiusJitter
    const sx = Math.sin(node.phi) * Math.cos(node.theta)
    const sy = Math.cos(node.phi)
    const sz = Math.sin(node.phi) * Math.sin(node.theta)
    const x1 = sx * cosY + sz * sinY
    const z1 = -sx * sinY + sz * cosY
    const y1 = sy * cosX - z1 * sinX
    const z2 = sy * sinX + z1 * cosX
    const scale = 0.72 + (z2 + 1) * 0.28
    const screenX = cx + x1 * r * scale
    const screenY = cy + y1 * r * scale
    node.screenX = screenX
    node.screenY = screenY
    node.depth = z2
    return { node, screenX, screenY, z: z2, scale }
  }).sort((a, b) => a.z - b.z)

  const frontNodes = projected.filter((item) => item.z > -0.25)
  for (let i = 0; i < frontNodes.length; i++) {
    const a = frontNodes[i]
    let linked = 0
    for (let j = i + 1; j < frontNodes.length && linked < 3; j++) {
      const b = frontNodes[j]
      const dx = a.screenX - b.screenX
      const dy = a.screenY - b.screenY
      const dist = Math.sqrt(dx * dx + dy * dy)
      const sameKind = a.node.kind === b.node.kind
      const maxDist = sameKind ? radius * 0.26 : radius * 0.18
      if (dist > maxDist) continue
      ctx.globalAlpha = Math.max(0.04, (1 - dist / maxDist) * (sameKind ? 0.22 : 0.08))
      ctx.strokeStyle = sameKind ? colorForKind(a.node.kind) : 'rgba(90,123,154,0.5)'
      ctx.lineWidth = sameKind ? 0.9 : 0.6
      ctx.beginPath()
      ctx.moveTo(a.screenX, a.screenY)
      ctx.lineTo(b.screenX, b.screenY)
      ctx.stroke()
      linked++
    }
  }
  ctx.globalAlpha = 1

  for (const item of projected) {
    const opacity = 0.25 + (item.z + 1) * 0.32
    const size = 2.2 + item.scale * 3.4
    ctx.globalAlpha = Math.min(0.95, opacity)
    ctx.fillStyle = colorForKind(item.node.kind)
    ctx.beginPath()
    ctx.arc(item.screenX, item.screenY, size, 0, Math.PI * 2)
    ctx.fill()
  }
  ctx.globalAlpha = 1
  if (!isSphereDragging.value) sphereAngle += 0.0012
  sphereFrame = requestAnimationFrame(drawSphere)
}

function renderVectorCloud() {
  buildSphereNodes()
  cancelAnimationFrame(sphereFrame)
  sphereFrame = requestAnimationFrame(drawSphere)
}

function updateSphereHover(event: PointerEvent | MouseEvent) {
  const wrap = vectorSphereRef.value
  if (!wrap) return
  const rect = wrap.getBoundingClientRect()
  const x = event.clientX - rect.left
  const y = event.clientY - rect.top
  let nearest: SphereNode | null = null
  let nearestDist = 999
  for (const node of sphereNodes.value) {
    const dx = (node.screenX || 0) - x
    const dy = (node.screenY || 0) - y
    const dist = Math.sqrt(dx * dx + dy * dy)
    if (dist < nearestDist && dist < 18 && (node.depth || 0) > -0.35) {
      nearest = node
      nearestDist = dist
    }
  }
  hoveredNode.value = nearest
}

function handleSpherePointerDown(event: PointerEvent) {
  isSphereDragging.value = true
  dragLastX = event.clientX
  dragLastY = event.clientY
  vectorSphereRef.value?.setPointerCapture(event.pointerId)
}

function handleSpherePointerMove(event: PointerEvent) {
  if (isSphereDragging.value) {
    const dx = event.clientX - dragLastX
    const dy = event.clientY - dragLastY
    sphereAngle += dx * 0.008
    sphereTilt = Math.max(-0.95, Math.min(0.95, sphereTilt + dy * 0.005))
    dragLastX = event.clientX
    dragLastY = event.clientY
    hoveredNode.value = null
    return
  }
  updateSphereHover(event)
}

function handleSpherePointerUp(event: PointerEvent) {
  isSphereDragging.value = false
  try {
    vectorSphereRef.value?.releasePointerCapture(event.pointerId)
  } catch {}
  updateSphereHover(event)
}

function handleSpherePointerLeave() {
  hoveredNode.value = null
  isSphereDragging.value = false
}

async function fetchStats() {
  const res: any = await api.get('/api/v1/dashboard/stats')
  dashboardStats.value = res.data || {}
}

async function fetchWorkflowStatus() {
  const res: any = await api.get('/api/v1/admin/workflows/status')
  workflowStatus.value = res.data || { persona: {}, knowledge: {}, vector_db: {} }
}

async function fetchTrend() {
  const res: any = await api.get('/api/v1/dashboard/collection-trend')
  renderTrend(res.data || [])
}

async function fetchLocationStats() {
  const res: any = await api.get('/api/v1/dashboard/location-stats')
  renderLocation(res.data || [])
}

async function fetchVectorCloud() {
  const res: any = await api.get('/api/v1/dashboard/vector-cloud', { params: { limit: 240 } })
  vectorCloud.value = res.data || { points: [], summary: { by_kind: [] } }
  renderVectorCloud()
}

async function refreshAll() {
  try {
    statsError.value = ''
    await Promise.all([fetchStats(), fetchWorkflowStatus(), fetchTrend(), fetchLocationStats(), fetchVectorCloud()])
  } catch (e) {
    statsError.value = '概览接口暂不可用，页面未使用前端假数据。'
  }
}

const bc = ref({ title: '', content: '', link: '' })
const bcLoading = ref(false)
const bcMsg = ref('')
const bcOk = ref(false)

async function sendBroadcast() {
  if (!bc.value.title.trim() || bcLoading.value) return
  bcLoading.value = true
  bcMsg.value = ''
  try {
    const res: any = await api.post('/api/v1/notifications/broadcast', {
      title: bc.value.title.trim(),
      content: bc.value.content.trim(),
      link: bc.value.link.trim(),
    })
    if (res.code !== 200) throw new Error(res.message || '发送失败')
    bcOk.value = true
    bcMsg.value = res.message || '已发送'
    bc.value = { title: '', content: '', link: '' }
  } catch (e: any) {
    bcOk.value = false
    bcMsg.value = e?.message || '发送失败'
  } finally {
    bcLoading.value = false
  }
}

function resizeCharts() {
  trendChart?.resize()
  locationChart?.resize()
  drawSphere()
}

onMounted(async () => {
  await nextTick()
  await refreshAll()
  window.addEventListener('resize', resizeCharts)
})

onUnmounted(() => {
  window.removeEventListener('resize', resizeCharts)
  trendChart?.dispose()
  locationChart?.dispose()
  cancelAnimationFrame(sphereFrame)
})
</script>

<style scoped>
.dashboard-page {
  max-width: 1480px;
}

.overview-hero {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 260px;
  gap: 24px;
  align-items: end;
  padding: 8px 0 24px;
  border-bottom: 1px solid var(--border-light);
  margin-bottom: 24px;
}

.eyebrow {
  margin: 0 0 4px;
  font-size: 13px;
  color: var(--accent-vermilion);
  letter-spacing: 0.12em;
}

.hero-copy {
  max-width: 760px;
  margin: 0;
}

.hero-health {
  border: 1px solid var(--border-color);
  padding: 18px;
  display: grid;
  gap: 4px;
  background: var(--bg-secondary);
}

.hero-health strong {
  font-family: var(--font-serif);
  font-size: 20px;
}

.hero-health small,
.metric-card small,
.infra-grid small,
.loop-item p,
.muted {
  color: var(--text-tertiary);
  font-size: 12px;
}

.health-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--warning);
}

.health-dot.healthy,
.status-pill.healthy,
.loop-icon.healthy {
  background: var(--success);
}

.health-dot.warning,
.status-pill.warning,
.loop-icon.warning {
  background: var(--warning);
}

.health-dot.empty,
.status-pill.empty,
.loop-icon.empty {
  background: var(--text-placeholder);
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 24px;
}

.metric-card {
  border: 1px solid var(--border-color);
  padding: 18px 20px;
  background: var(--bg-primary);
  display: grid;
  gap: 4px;
}

.metric-card span,
.infra-grid span {
  color: var(--text-secondary);
  font-size: 13px;
}

.metric-card strong,
.infra-grid strong {
  font-family: var(--font-serif);
  font-size: 28px;
  line-height: 1.2;
}

.dashboard-layout {
  display: grid;
  grid-template-columns: minmax(420px, 0.92fr) minmax(520px, 1.08fr);
  gap: 20px;
  align-items: stretch;
}

.left-column,
.right-column {
  min-width: 0;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  gap: 20px;
}

.dashboard-layout .card,
.lower-grid .card {
  margin-bottom: 0;
}

.loop-card,
.right-column > .card:first-child {
  min-height: 226px;
}

.loop-list {
  display: grid;
  gap: 14px;
}

.loop-item {
  display: grid;
  grid-template-columns: 14px minmax(0, 1fr) auto;
  gap: 12px;
  align-items: start;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--border-light);
}

.loop-item:last-child {
  border-bottom: none;
  padding-bottom: 0;
}

.loop-item strong {
  font-size: 14px;
}

.loop-item p {
  margin: 2px 0 0;
}

.loop-item span:last-child {
  font-family: var(--font-serif);
  color: var(--text-primary);
}

.loop-icon {
  width: 10px;
  height: 10px;
  margin-top: 9px;
  border-radius: 50%;
}

.status-pill {
  color: var(--bg-primary);
  font-size: 12px;
  line-height: 1;
  padding: 6px 10px;
}

.infra-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.infra-grid > div {
  border-left: 2px solid var(--border-color);
  padding-left: 14px;
  display: grid;
  gap: 4px;
}

.chart-md {
  height: 280px;
}

.vector-card {
  min-height: 500px;
  display: flex;
  flex-direction: column;
}

.vector-sphere-wrap {
  position: relative;
  min-height: 420px;
  flex: 1;
  overflow: hidden;
  border: 1px solid var(--border-light);
  cursor: grab;
  touch-action: none;
  user-select: none;
  background:
    radial-gradient(circle at 50% 50%, rgba(255, 255, 255, 0.88), rgba(245, 245, 240, 0.62) 54%, rgba(239, 238, 233, 0.42)),
    linear-gradient(180deg, rgba(255,255,255,0.55), rgba(250,249,246,0.2));
}

.vector-sphere-wrap.dragging {
  cursor: grabbing;
}

.vector-sphere {
  display: block;
  width: 100%;
  height: 100%;
}

.sphere-core {
  position: absolute;
  left: 50%;
  top: 50%;
  transform: translate(-50%, -50%);
  width: 118px;
  height: 118px;
  border: 1px solid rgba(90, 89, 86, 0.18);
  border-radius: 50%;
  display: grid;
  align-content: center;
  justify-items: center;
  pointer-events: none;
  background: rgba(250, 249, 246, 0.58);
  box-shadow: inset 0 0 32px rgba(123, 141, 110, 0.08);
}

.sphere-core strong {
  font-family: var(--font-serif);
  font-size: 24px;
  line-height: 1.1;
}

.sphere-core span {
  color: var(--text-tertiary);
  font-size: 11px;
  letter-spacing: 0.08em;
}

.sphere-tooltip {
  position: absolute;
  z-index: 3;
  max-width: 240px;
  padding: 8px 10px;
  border: 1px solid var(--border-color);
  background: rgba(250, 249, 246, 0.96);
  pointer-events: none;
  box-shadow: 0 8px 24px rgba(44, 43, 41, 0.08);
}

.sphere-tooltip strong,
.sphere-tooltip span {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sphere-tooltip strong {
  font-size: 13px;
}

.sphere-tooltip span {
  color: var(--text-tertiary);
  font-size: 12px;
}

.legend-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 14px;
  padding-top: 10px;
  border-top: 1px solid var(--border-light);
}

.legend-row span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--text-secondary);
  font-size: 12px;
}

.legend-row i {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.lower-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 420px;
  gap: 20px;
  align-items: stretch;
}

.broadcast-form {
  display: grid;
  gap: 10px;
}

.broadcast-form .btn {
  justify-content: center;
}

.stats-error,
.msg-error {
  color: var(--danger);
  font-size: 13px;
}

.msg-ok {
  color: var(--success);
  font-size: 13px;
}

@media (max-width: 1180px) {
  .overview-hero,
  .dashboard-layout,
  .lower-grid {
    grid-template-columns: 1fr;
  }

  .metric-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 720px) {
  .metric-grid,
  .infra-grid {
    grid-template-columns: 1fr;
  }
}
</style>
