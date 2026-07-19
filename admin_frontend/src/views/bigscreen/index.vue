<template>
  <div class="bigscreen">
    <header class="bs-header">
      <div class="bs-header-side left">
        <span class="bs-chip">在线用户 {{ overview.total_users }}</span>
        <span class="bs-chip">讨论群 {{ overview.total_rooms }}</span>
      </div>
      <div class="bs-title-wrap">
        <h1 class="bs-title">智绘职路 · 高校就业智脑数据大屏</h1>
        <span class="bs-title-rule"></span>
      </div>
      <div class="bs-header-side right">
        <span class="bs-clock">{{ clock }}</span>
        <button class="bs-exit" @click="goBack">返回中台</button>
      </div>
    </header>

    <div class="bs-body">
      <!-- 左列 -->
      <section class="bs-col">
        <div class="bs-panel">
          <div class="bs-panel-title">核心指标</div>
          <div class="bs-metrics">
            <div class="bs-metric"><div class="bs-metric-num">{{ overview.total_jobs }}</div><div class="bs-metric-label">岗位总量</div></div>
            <div class="bs-metric"><div class="bs-metric-num">{{ overview.total_applications }}</div><div class="bs-metric-label">投递总数</div></div>
            <div class="bs-metric"><div class="bs-metric-num">{{ overview.total_resumes }}</div><div class="bs-metric-label">在线简历</div></div>
            <div class="bs-metric"><div class="bs-metric-num">{{ overview.total_interviews }}</div><div class="bs-metric-label">模拟面试</div></div>
            <div class="bs-metric"><div class="bs-metric-num">{{ overview.total_cities }}</div><div class="bs-metric-label">覆盖城市</div></div>
            <div class="bs-metric"><div class="bs-metric-num">{{ overview.total_messages }}</div><div class="bs-metric-label">互动消息</div></div>
          </div>
        </div>
        <div class="bs-panel grow">
          <div class="bs-panel-title">招聘方向分布</div>
          <div ref="catRef" class="bs-chart"></div>
        </div>
        <div class="bs-panel grow">
          <div class="bs-panel-title">各方向平均薪资 (K)</div>
          <div ref="salaryRef" class="bs-chart"></div>
        </div>
      </section>

      <!-- 中列：3D 地球 -->
      <section class="bs-col center">
        <div class="bs-panel globe-panel">
          <div class="bs-panel-title">岗位城市分布 · 3D 地球</div>
          <div ref="globeRef" class="bs-globe"></div>
        </div>
        <div class="bs-panel">
          <div class="bs-panel-title">近 14 天岗位增长趋势</div>
          <div ref="trendRef" class="bs-chart" style="height:150px;"></div>
        </div>
      </section>

      <!-- 右列 -->
      <section class="bs-col">
        <div class="bs-panel grow">
          <div class="bs-panel-title">热门技能词云</div>
          <div ref="wordRef" class="bs-chart"></div>
        </div>
        <div class="bs-panel grow">
          <div class="bs-panel-title">热门城市 TOP</div>
          <div ref="cityRef" class="bs-chart"></div>
        </div>
        <div class="bs-panel">
          <div class="bs-panel-title">最新岗位播报</div>
          <div class="bs-ticker">
            <div class="bs-ticker-track">
              <div v-for="(t, i) in tickerLoop" :key="i" class="bs-ticker-item">
                <span class="bs-ticker-dot"></span>
                <span class="bs-ticker-title">{{ t.title }}</span>
                <span class="bs-ticker-meta">{{ t.company }} · {{ t.city }} · {{ t.salary }}</span>
              </div>
            </div>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted, nextTick, computed } from 'vue'
import { useRouter } from 'vue-router'
import * as echarts from 'echarts'
import 'echarts-gl'
import 'echarts-wordcloud'
import api from '../../api'
import { bottomLegend, chartColors, chartGrid, chartPalette, pieSeriesLayout } from '../../utils/chartTheme'

const router = useRouter()
const overview = ref<any>({ total_jobs: 0, total_users: 0, total_applications: 0, total_rooms: 0, total_messages: 0, total_resumes: 0, total_interviews: 0, total_cities: 0 })
const ticker = ref<any[]>([])
const clock = ref('')

const catRef = ref<HTMLDivElement>()
const salaryRef = ref<HTMLDivElement>()
const globeRef = ref<HTMLDivElement>()
const trendRef = ref<HTMLDivElement>()
const wordRef = ref<HTMLDivElement>()
const cityRef = ref<HTMLDivElement>()
const charts: echarts.ECharts[] = []
let clockTimer: number | undefined
let refreshTimer: number | undefined

const tickerLoop = computed(() => ticker.value.length ? [...ticker.value, ...ticker.value] : [])

const CITY_COORDS: Record<string, [number, number]> = {
  北京: [116.40, 39.90], 上海: [121.47, 31.23], 广州: [113.26, 23.13], 深圳: [114.06, 22.55],
  成都: [104.07, 30.57], 杭州: [120.15, 30.28], 武汉: [114.30, 30.59], 西安: [108.94, 34.34],
  南京: [118.80, 32.06], 重庆: [106.55, 29.56], 苏州: [120.62, 31.32], 天津: [117.20, 39.13],
  长沙: [112.94, 28.23], 郑州: [113.62, 34.75], 青岛: [120.38, 36.07], 合肥: [117.28, 31.86],
  福州: [119.30, 26.08], 厦门: [118.09, 24.48], 昆明: [102.83, 24.88], 济南: [117.00, 36.65],
  大连: [121.62, 38.92], 宁波: [121.55, 29.88], 沈阳: [123.43, 41.80], 无锡: [120.30, 31.57],
  东莞: [113.75, 23.02], 珠海: [113.55, 22.27], 佛山: [113.12, 23.02], 南昌: [115.86, 28.68],
  贵阳: [106.71, 26.65], 南宁: [108.37, 22.82], 哈尔滨: [126.53, 45.80], 石家庄: [114.51, 38.04],
  绵阳: [104.73, 31.47],
}

// 用 BASE_URL 拼路径：生产构建 --base=/admin/ 后该文件实际落在 /admin/geo/...，
// 写成站点根路径 '/geo/...' 只在本地 dev（base 为 '/'）时凑巧能命中，生产环境会 404。
const WORLD_GEO_URL = `${import.meta.env.BASE_URL}geo/ne_110m_admin_0_countries.json`
let globeTextureCache: Promise<{ baseTexture: string; heightTexture: string }> | undefined

function projectLngLat(lng: number, lat: number, width: number, height: number): [number, number] {
  return [((lng + 180) / 360) * width, ((90 - lat) / 180) * height]
}

function drawGeoRing(ctx: CanvasRenderingContext2D, ring: number[][], width: number, height: number) {
  let previousLng: number | undefined
  ring.forEach((coord, index) => {
    const lng = Number(coord[0])
    const lat = Number(coord[1])
    const [x, y] = projectLngLat(lng, lat, width, height)
    const wrapped = previousLng !== undefined && Math.abs(lng - previousLng) > 180
    if (index === 0 || wrapped) ctx.moveTo(x, y)
    else ctx.lineTo(x, y)
    previousLng = lng
  })
}

function drawWorldGeoJson(
  ctx: CanvasRenderingContext2D,
  geojson: any,
  width: number,
  height: number,
  fill: string,
  stroke: string,
  chinaOnly = false,
) {
  const features = Array.isArray(geojson?.features) ? geojson.features : []
  features.forEach((feature: any) => {
    const adminName = String(feature?.properties?.ADMIN || feature?.properties?.NAME || '')
    // Natural Earth 把台湾拆成独立 Admin-0 要素（ADMIN: 'Taiwan'），
    // 标红时需要一并包含，否则地图上台湾会缺色，看起来像"漏标"。
    if (chinaOnly && adminName !== 'China' && adminName !== 'Taiwan') return
    const geometry = feature?.geometry
    if (!geometry) return
    const polygons = geometry.type === 'Polygon'
      ? [geometry.coordinates]
      : geometry.type === 'MultiPolygon'
        ? geometry.coordinates
        : []
    if (!polygons.length) return

    ctx.beginPath()
    polygons.forEach((polygon: number[][][]) => {
      polygon.forEach(ring => drawGeoRing(ctx, ring, width, height))
    })
    ctx.closePath()
    ctx.fillStyle = fill
    ctx.fill('evenodd')
    ctx.strokeStyle = stroke
    ctx.lineWidth = chinaOnly ? 2.2 : 0.9
    ctx.stroke()
  })
}

function makeGlobeTexture(geojson: any, heightOnly = false): string {
  const c = document.createElement('canvas')
  c.width = 1200; c.height = 600
  const ctx = c.getContext('2d')!

  if (heightOnly) {
    ctx.fillStyle = '#050505'
    ctx.fillRect(0, 0, c.width, c.height)
    drawWorldGeoJson(ctx, geojson, c.width, c.height, '#7e7e7e', '#7e7e7e')
    drawWorldGeoJson(ctx, geojson, c.width, c.height, '#b6b6b6', '#b6b6b6', true)
    return c.toDataURL()
  }

  const sea = ctx.createLinearGradient(0, 0, 0, c.height)
  sea.addColorStop(0, '#d7e1e7')
  sea.addColorStop(0.48, '#c9d6de')
  sea.addColorStop(1, '#b7c7d2')
  ctx.fillStyle = sea
  ctx.fillRect(0, 0, c.width, c.height)

  ctx.strokeStyle = 'rgba(90,123,154,0.16)'
  ctx.lineWidth = 1
  for (let x = 0; x <= c.width; x += c.width / 24) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, c.height); ctx.stroke() }
  for (let y = 0; y <= c.height; y += c.height / 12) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(c.width, y); ctx.stroke() }

  drawWorldGeoJson(ctx, geojson, c.width, c.height, 'rgba(218, 212, 188, 0.86)', 'rgba(111, 121, 104, 0.56)')
  drawWorldGeoJson(ctx, geojson, c.width, c.height, 'rgba(194, 59, 34, 0.18)', 'rgba(194, 59, 34, 0.78)', true)

  ctx.fillStyle = 'rgba(255,255,255,0.10)'
  for (let i = 0; i < 420; i += 1) ctx.fillRect(Math.random() * c.width, Math.random() * c.height, 1, 1)
  return c.toDataURL()
}

async function getGlobeTextures() {
  if (!globeTextureCache) {
    globeTextureCache = fetch(WORLD_GEO_URL)
      .then(res => {
        if (!res.ok) throw new Error(`Failed to load globe geojson: ${res.status}`)
        return res.json()
      })
      .then(geojson => ({
        baseTexture: makeGlobeTexture(geojson),
        heightTexture: makeGlobeTexture(geojson, true),
      }))
  }
  return globeTextureCache
}

async function renderGlobe(cities: any[]) {
  if (!globeRef.value) return
  const textures = await getGlobeTextures()
  const points = cities
    .filter(c => CITY_COORDS[c.name])
    .map(c => ({ name: c.name, rawValue: Number(c.value) || 0, value: [...CITY_COORDS[c.name], 0] }))
  const maxV = Math.max(1, ...points.map(c => c.rawValue))
  const topCityNames = new Set(points.slice().sort((a, b) => b.rawValue - a.rawValue).slice(0, 6).map(c => c.name))
  const c = echarts.init(globeRef.value)
  charts.push(c)
  c.setOption({
    backgroundColor: 'transparent',
    tooltip: {
      formatter: (p: any) => `${p.name}<br/>岗位数：${p.data?.rawValue ?? p.value?.[2] ?? 0}`,
    },
    globe: {
      baseTexture: textures.baseTexture,
      shading: 'color',
      environment: 'none',
      globeRadius: 92,
      atmosphere: { show: true, color: 'rgba(90,150,180,0.14)' },
      viewControl: {
        autoRotate: true,
        autoRotateSpeed: 1.8,
        distance: 185,
        alpha: 28,
        beta: 110,
        rotateSensitivity: 1.4,
        zoomSensitivity: 0.6,
      },
    },
    series: [
      {
        type: 'scatter3D',
        coordinateSystem: 'globe',
        symbolSize: (_val: any, params: any) => 4 + (Number(params?.data?.rawValue || 0) / maxV) * 10,
        itemStyle: { color: chartColors.vermilion, opacity: 0.95, borderColor: '#fff', borderWidth: 0.8 },
        label: {
          show: true,
          formatter: (p: any) => topCityNames.has(p.data.name) ? p.data.name : '',
          distance: 0,
          textStyle: { color: chartColors.textSecondary, fontSize: 11, borderWidth: 0, backgroundColor: 'rgba(251,250,247,0.72)' },
        },
        emphasis: {
          label: { show: true, formatter: (p: any) => `${p.data.name} ${p.data.rawValue}` },
          itemStyle: { color: chartColors.gold, opacity: 0.98 },
        },
        data: points,
      },
    ],
  })
}

function axisCommon() {
  return {
    axisLabel: { color: chartColors.textSecondary },
    axisLine: { lineStyle: { color: chartColors.border } },
    splitLine: { lineStyle: { color: chartColors.borderLight } },
  }
}

function renderCharts(d: any) {
  const palette = chartPalette()
  // 方向分布（环形 + 底部滚动图例，避免标签挤叠）
  if (catRef.value) {
    const c = echarts.init(catRef.value); charts.push(c)
    c.setOption({
      tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
      legend: bottomLegend((d.categories || []).map((x: any) => x.name)),
      series: [{
        type: 'pie', ...pieSeriesLayout(),
        itemStyle: { borderColor: '#fbfaf7', borderWidth: 2 },
        data: (d.categories || []).map((x: any, i: number) => ({ name: x.name, value: x.value, itemStyle: { color: palette[i % palette.length] } })),
      }],
    })
  }
  // 薪资条形
  if (salaryRef.value) {
    const c = echarts.init(salaryRef.value); charts.push(c)
    const items = (d.salary || []).slice(0, 8).reverse()
    c.setOption({
      grid: chartGrid({ left: 76, right: 24, top: 12, bottom: 24 }),
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      xAxis: { type: 'value', ...axisCommon() },
      yAxis: { type: 'category', data: items.map((x: any) => x.category), ...axisCommon(), splitLine: { show: false } },
      series: [{ type: 'bar', data: items.map((x: any) => x.avg), barWidth: '55%',
        itemStyle: { borderRadius: [0, 4, 4, 0], color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [{ offset: 0, color: chartColors.sage }, { offset: 1, color: chartColors.success }]) } }],
    })
  }
  // 趋势
  if (trendRef.value) {
    const c = echarts.init(trendRef.value); charts.push(c)
    c.setOption({
      grid: chartGrid({ left: 44, right: 20, top: 16, bottom: 28 }),
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'category', data: (d.trend || []).map((x: any) => x.date.slice(5)), ...axisCommon(), splitLine: { show: false } },
      yAxis: { type: 'value', ...axisCommon() },
      series: [{ type: 'line', smooth: true, data: (d.trend || []).map((x: any) => x.value),
        areaStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: 'rgba(90,123,154,0.35)' }, { offset: 1, color: 'rgba(90,123,154,0.02)' }]) },
        lineStyle: { color: chartColors.info, width: 2 }, itemStyle: { color: chartColors.info } }],
    })
  }
  // 词云
  if (wordRef.value) {
    const c = echarts.init(wordRef.value); charts.push(c)
    c.setOption({
      tooltip: { show: true },
      series: [{
        type: 'wordCloud', shape: 'circle', width: '95%', height: '95%',
        sizeRange: [12, 40], rotationRange: [-30, 30], gridSize: 6,
        textStyle: { color: () => palette[Math.floor(Math.random() * palette.length)] },
        emphasis: { textStyle: { fontWeight: 'bold' } },
        data: (d.word_cloud || []).map((x: any) => ({ name: x.name, value: x.value })),
      }],
    })
  }
  // 热门城市条形
  if (cityRef.value) {
    const c = echarts.init(cityRef.value); charts.push(c)
    const items = (d.cities || []).slice(0, 10).reverse()
    c.setOption({
      grid: chartGrid({ left: 68, right: 24, top: 12, bottom: 24 }),
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      xAxis: { type: 'value', ...axisCommon() },
      yAxis: { type: 'category', data: items.map((x: any) => x.name), ...axisCommon(), splitLine: { show: false } },
      series: [{ type: 'bar', data: items.map((x: any) => x.value), barWidth: '55%',
        itemStyle: { borderRadius: [0, 4, 4, 0], color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [{ offset: 0, color: chartColors.gold }, { offset: 1, color: chartColors.vermilion }]) } }],
    })
  }
}

async function load() {
  try {
    const res: any = await api.get('/api/v1/admin/bigscreen')
    const d = res.data || {}
    overview.value = d.overview || overview.value
    ticker.value = d.ticker || []
    await nextTick()
    charts.forEach(c => c.dispose()); charts.length = 0
    try {
      await renderGlobe(d.cities || [])
    } catch (globeErr) {
      // 地球贴图（geojson）加载失败不应该拖垮其余图表的渲染
      console.error('[bigscreen] renderGlobe failed:', globeErr)
    }
    renderCharts(d)
  } catch (err) {
    console.error('[bigscreen] load failed:', err)
  }
}

function tick() {
  clock.value = new Date().toLocaleString('zh-CN', { hour12: false })
}
function onResize() { charts.forEach(c => c.resize()) }
function goBack() { router.push('/dashboard') }

onMounted(() => {
  tick(); load()
  clockTimer = window.setInterval(tick, 1000)
  refreshTimer = window.setInterval(load, 60000)
  window.addEventListener('resize', onResize)
})
onUnmounted(() => {
  if (clockTimer) clearInterval(clockTimer)
  if (refreshTimer) clearInterval(refreshTimer)
  window.removeEventListener('resize', onResize)
  charts.forEach(c => c.dispose())
})
</script>

<style scoped>
.bigscreen {
  position: fixed; inset: 0; z-index: 2000;
  background:
    radial-gradient(ellipse at 50% -10%, rgba(194,59,34,0.05) 0%, transparent 45%),
    var(--bg-secondary, #f4f2ec);
  color: var(--text-primary, #2b2a27);
  display: flex; flex-direction: column;
  font-family: var(--font-sans, system-ui);
  overflow: hidden;
}
.bs-header {
  display: flex; align-items: center; justify-content: space-between;
  padding: 14px 28px; border-bottom: 1px solid var(--border-color, #e0dfdb);
  background: var(--bg-primary, #fbfaf7);
}
.bs-title-wrap { display: flex; flex-direction: column; align-items: center; gap: 6px; }
.bs-title {
  font-size: 25px; font-weight: 700; letter-spacing: 0.18em; margin: 0;
  color: var(--text-primary, #2b2a27);
}
.bs-title-rule {
  width: 120px; height: 2px;
  background: linear-gradient(90deg, transparent, var(--accent-vermilion, #C23B22), transparent);
}
.bs-header-side { display: flex; align-items: center; gap: 12px; min-width: 260px; }
.bs-header-side.right { justify-content: flex-end; }
.bs-chip { font-size: 13px; padding: 4px 12px; border: 1px solid var(--border-color, #e0dfdb); border-radius: 20px; color: var(--text-secondary, #5a5956); background: var(--bg-secondary, #f4f2ec); }
.bs-clock { font-size: 14px; color: var(--text-tertiary, #8b8a86); font-variant-numeric: tabular-nums; }
.bs-exit { background: var(--bg-secondary, #f4f2ec); border: 1px solid var(--border-color, #e0dfdb); color: var(--text-secondary, #5a5956); padding: 5px 14px; border-radius: 6px; cursor: pointer; font-size: 13px; transition: all 0.2s; }
.bs-exit:hover { color: var(--accent-vermilion, #C23B22); border-color: var(--accent-vermilion, #C23B22); }

.bs-body { flex: 1; display: grid; grid-template-columns: 1fr 1.3fr 1fr; gap: 16px; padding: 16px 20px; min-height: 0; }
.bs-col { display: flex; flex-direction: column; gap: 16px; min-height: 0; }
.bs-col.center { min-height: 0; }

.bs-panel {
  background: var(--bg-primary, #fbfaf7);
  border: 1px solid var(--border-color, #e0dfdb);
  border-radius: 10px; padding: 12px 14px; position: relative;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04);
  display: flex; flex-direction: column; min-height: 0; overflow: hidden;
}
.bs-panel.grow { flex: 1; }
.bs-panel-title {
  font-size: 14px; color: var(--text-primary, #2b2a27); letter-spacing: 0.1em; margin-bottom: 8px;
  padding-left: 10px; border-left: 3px solid var(--accent-vermilion, #C23B22); flex: 0 0 auto; font-weight: 600;
}
.bs-chart { flex: 1; width: 100%; min-height: 0; }
.globe-panel { flex: 1; }
.bs-globe {
  flex: 1; width: 100%; min-height: 0;
  background: radial-gradient(ellipse at 50% 42%, rgba(90,123,154,0.10) 0%, transparent 62%);
}

.bs-metrics { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }
.bs-metric { text-align: center; padding: 10px 4px; background: var(--bg-secondary, #f4f2ec); border-radius: 8px; border: 1px solid var(--border-light, #edece8); }
.bs-metric-num { font-size: 26px; font-weight: 700; color: var(--accent-vermilion, #C23B22); font-variant-numeric: tabular-nums; }
.bs-metric-label { font-size: 12px; color: var(--text-tertiary, #8b8a86); margin-top: 2px; }

.bs-ticker { height: 96px; overflow: hidden; position: relative; }
.bs-ticker-track { animation: bs-scroll 18s linear infinite; }
.bs-ticker-item { display: flex; align-items: center; gap: 8px; padding: 6px 4px; border-bottom: 1px dashed var(--border-light, #edece8); font-size: 13px; }
.bs-ticker-dot { width: 6px; height: 6px; border-radius: 50%; background: var(--accent-sage, #7B8D6E); flex: 0 0 auto; }
.bs-ticker-title { color: var(--text-primary, #2b2a27); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 140px; }
.bs-ticker-meta { color: var(--text-tertiary, #8b8a86); font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
@keyframes bs-scroll { from { transform: translateY(0); } to { transform: translateY(-50%); } }

@media (max-width: 1200px) {
  .bs-body { grid-template-columns: 1fr; overflow-y: auto; }
}
</style>
