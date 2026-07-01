<template>
  <div class="bigscreen">
    <header class="bs-header">
      <div class="bs-header-side left">
        <span class="bs-chip">在线用户 {{ overview.total_users }}</span>
        <span class="bs-chip">讨论群 {{ overview.total_rooms }}</span>
      </div>
      <h1 class="bs-title">数智职导 · 大学生就业数据大屏</h1>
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
}

/** 生成一张风格化地球贴图（深蓝海洋 + 经纬网格），避免依赖外部纹理资源。 */
function makeGlobeTexture(): string {
  const c = document.createElement('canvas')
  c.width = 1024; c.height = 512
  const ctx = c.getContext('2d')!
  const grd = ctx.createLinearGradient(0, 0, 0, 512)
  grd.addColorStop(0, '#0a2a4a'); grd.addColorStop(0.5, '#0d3a5c'); grd.addColorStop(1, '#0a2540')
  ctx.fillStyle = grd; ctx.fillRect(0, 0, 1024, 512)
  ctx.strokeStyle = 'rgba(80,180,230,0.18)'; ctx.lineWidth = 1
  for (let x = 0; x <= 1024; x += 1024 / 24) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, 512); ctx.stroke() }
  for (let y = 0; y <= 512; y += 512 / 12) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(1024, y); ctx.stroke() }
  return c.toDataURL()
}

function renderGlobe(cities: any[]) {
  if (!globeRef.value) return
  const points = cities
    .filter(c => CITY_COORDS[c.name])
    .map(c => ({ name: c.name, value: [...CITY_COORDS[c.name], c.value] }))
  const maxV = Math.max(1, ...cities.map(c => c.value))
  const c = echarts.init(globeRef.value)
  charts.push(c)
  c.setOption({
    backgroundColor: 'transparent',
    globe: {
      baseTexture: makeGlobeTexture(),
      shading: 'color',
      environment: 'transparent',
      globeRadius: 82,
      atmosphere: { show: true, color: 'rgba(80,180,230,0.35)' },
      viewControl: { autoRotate: true, autoRotateSpeed: 8, distance: 200, alpha: 30, beta: 110, rotateSensitivity: 2 },
    },
    series: [
      {
        type: 'scatter3D', coordinateSystem: 'globe',
        blendMode: 'lighter',
        symbolSize: (val: any) => 6 + (val[2] / maxV) * 22,
        itemStyle: { color: '#3fe0c9', opacity: 0.9, borderColor: '#fff', borderWidth: 0.5 },
        label: { show: true, formatter: (p: any) => p.data.name, textStyle: { color: '#cfeff0', fontSize: 11 }, distance: 4 },
        data: points,
      },
    ],
  })
}

function renderCharts(d: any) {
  // 方向分布（玫瑰饼）
  if (catRef.value) {
    const c = echarts.init(catRef.value); charts.push(c)
    c.setOption({
      tooltip: { trigger: 'item' },
      series: [{
        type: 'pie', radius: ['30%', '70%'], center: ['50%', '50%'], roseType: 'radius',
        itemStyle: { borderColor: '#0a1929', borderWidth: 2 },
        label: { color: '#bcd6e6', fontSize: 11 },
        data: (d.categories || []).map((x: any, i: number) => ({ name: x.name, value: x.value, itemStyle: { color: NEON[i % NEON.length] } })),
      }],
    })
  }
  // 薪资条形
  if (salaryRef.value) {
    const c = echarts.init(salaryRef.value); charts.push(c)
    const items = (d.salary || []).slice(0, 8).reverse()
    c.setOption({
      grid: { left: 70, right: 24, top: 10, bottom: 20 },
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'value', axisLabel: { color: '#7fa8c0' }, splitLine: { lineStyle: { color: 'rgba(80,140,180,0.12)' } } },
      yAxis: { type: 'category', data: items.map((x: any) => x.category), axisLabel: { color: '#bcd6e6' } },
      series: [{ type: 'bar', data: items.map((x: any) => x.avg), barWidth: '55%',
        itemStyle: { color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [{ offset: 0, color: '#2a7fb8' }, { offset: 1, color: '#3fe0c9' }]) } }],
    })
  }
  // 趋势
  if (trendRef.value) {
    const c = echarts.init(trendRef.value); charts.push(c)
    c.setOption({
      grid: { left: 40, right: 20, top: 16, bottom: 24 },
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'category', data: (d.trend || []).map((x: any) => x.date.slice(5)), axisLabel: { color: '#7fa8c0', fontSize: 10 } },
      yAxis: { type: 'value', axisLabel: { color: '#7fa8c0' }, splitLine: { lineStyle: { color: 'rgba(80,140,180,0.12)' } } },
      series: [{ type: 'line', smooth: true, data: (d.trend || []).map((x: any) => x.value),
        areaStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: 'rgba(63,224,201,0.5)' }, { offset: 1, color: 'rgba(63,224,201,0.02)' }]) },
        lineStyle: { color: '#3fe0c9' }, itemStyle: { color: '#3fe0c9' } }],
    })
  }
  // 词云
  if (wordRef.value) {
    const c = echarts.init(wordRef.value); charts.push(c)
    c.setOption({
      tooltip: { show: true },
      series: [{
        type: 'wordCloud', shape: 'circle', width: '95%', height: '95%',
        sizeRange: [12, 42], rotationRange: [-45, 45], gridSize: 6,
        textStyle: { color: () => NEON[Math.floor(Math.random() * NEON.length)] },
        data: (d.word_cloud || []).map((x: any) => ({ name: x.name, value: x.value })),
      }],
    })
  }
  // 热门城市条形
  if (cityRef.value) {
    const c = echarts.init(cityRef.value); charts.push(c)
    const items = (d.cities || []).slice(0, 10).reverse()
    c.setOption({
      grid: { left: 60, right: 24, top: 10, bottom: 20 },
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'value', axisLabel: { color: '#7fa8c0' }, splitLine: { lineStyle: { color: 'rgba(80,140,180,0.12)' } } },
      yAxis: { type: 'category', data: items.map((x: any) => x.name), axisLabel: { color: '#bcd6e6' } },
      series: [{ type: 'bar', data: items.map((x: any) => x.value), barWidth: '55%',
        itemStyle: { color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [{ offset: 0, color: '#b8975a' }, { offset: 1, color: '#f0d78a' }]) } }],
    })
  }
}

const NEON = ['#3fe0c9', '#2a9fd8', '#f0d78a', '#e86a6a', '#8a7ff0', '#5ad18a', '#f09a5a']

async function load() {
  try {
    const res: any = await api.get('/api/v1/admin/bigscreen')
    const d = res.data || {}
    overview.value = d.overview || overview.value
    ticker.value = d.ticker || []
    await nextTick()
    charts.forEach(c => c.dispose()); charts.length = 0
    renderGlobe(d.cities || [])
    renderCharts(d)
  } catch { /* ignore */ }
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
  background: radial-gradient(ellipse at 50% 0%, #0e2c4a 0%, #071a2e 55%, #04101c 100%);
  color: #d6ecf7; display: flex; flex-direction: column;
  font-family: var(--font-sans, system-ui);
  overflow: hidden;
}
.bs-header {
  display: flex; align-items: center; justify-content: space-between;
  padding: 14px 28px; border-bottom: 1px solid rgba(80,160,210,0.25);
  background: linear-gradient(180deg, rgba(20,60,100,0.5), transparent);
}
.bs-title {
  font-size: 26px; font-weight: 700; letter-spacing: 0.18em; margin: 0;
  background: linear-gradient(90deg, #7fe6ff, #3fe0c9); -webkit-background-clip: text;
  background-clip: text; color: transparent; text-shadow: 0 0 18px rgba(63,224,201,0.25);
}
.bs-header-side { display: flex; align-items: center; gap: 12px; min-width: 260px; }
.bs-header-side.right { justify-content: flex-end; }
.bs-chip { font-size: 13px; padding: 4px 12px; border: 1px solid rgba(80,180,230,0.35); border-radius: 20px; color: #8fd8e6; }
.bs-clock { font-size: 14px; color: #9fc6da; font-variant-numeric: tabular-nums; }
.bs-exit { background: rgba(80,160,210,0.15); border: 1px solid rgba(80,180,230,0.4); color: #bfe6f2; padding: 5px 14px; border-radius: 6px; cursor: pointer; font-size: 13px; }
.bs-exit:hover { background: rgba(80,180,230,0.3); }

.bs-body { flex: 1; display: grid; grid-template-columns: 1fr 1.3fr 1fr; gap: 16px; padding: 16px 20px; min-height: 0; }
.bs-col { display: flex; flex-direction: column; gap: 16px; min-height: 0; }
.bs-col.center { min-height: 0; }

.bs-panel {
  background: rgba(12,40,68,0.55); border: 1px solid rgba(80,160,210,0.28);
  border-radius: 10px; padding: 12px 14px; position: relative;
  box-shadow: inset 0 0 24px rgba(20,80,130,0.25);
  display: flex; flex-direction: column; min-height: 0;
}
.bs-panel.grow { flex: 1; }
.bs-panel-title {
  font-size: 14px; color: #7fe6ff; letter-spacing: 0.1em; margin-bottom: 8px;
  padding-left: 10px; border-left: 3px solid #3fe0c9; flex: 0 0 auto;
}
.bs-chart { flex: 1; width: 100%; min-height: 150px; }
.globe-panel { flex: 1; }
.bs-globe { flex: 1; width: 100%; min-height: 320px; }

.bs-metrics { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }
.bs-metric { text-align: center; padding: 10px 4px; background: rgba(20,60,100,0.35); border-radius: 8px; border: 1px solid rgba(80,160,210,0.2); }
.bs-metric-num { font-size: 26px; font-weight: 700; color: #3fe0c9; font-variant-numeric: tabular-nums; text-shadow: 0 0 12px rgba(63,224,201,0.4); }
.bs-metric-label { font-size: 12px; color: #9fc6da; margin-top: 2px; }

.bs-ticker { height: 96px; overflow: hidden; position: relative; }
.bs-ticker-track { animation: bs-scroll 18s linear infinite; }
.bs-ticker-item { display: flex; align-items: center; gap: 8px; padding: 6px 4px; border-bottom: 1px dashed rgba(80,160,210,0.18); font-size: 13px; }
.bs-ticker-dot { width: 6px; height: 6px; border-radius: 50%; background: #3fe0c9; flex: 0 0 auto; box-shadow: 0 0 8px #3fe0c9; }
.bs-ticker-title { color: #d6ecf7; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 140px; }
.bs-ticker-meta { color: #7fa8c0; font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
@keyframes bs-scroll { from { transform: translateY(0); } to { transform: translateY(-50%); } }

@media (max-width: 1200px) {
  .bs-body { grid-template-columns: 1fr; overflow-y: auto; }
}
</style>
