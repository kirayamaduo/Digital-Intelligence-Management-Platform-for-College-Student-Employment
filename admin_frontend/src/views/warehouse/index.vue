<template>
  <div class="warehouse-page page-container">
    <h2 class="section-title">数据仓库</h2>
    <p class="muted" style="margin:-6px 0 18px;font-size:13px;">
      ODS（原始采集）→ DWD（清洗明细）→ DWS（主题汇总）三层数仓的规模与分布概览。
    </p>

    <!-- 分层规模 -->
    <div class="layer-grid">
      <div class="card layer-card ods">
        <div class="layer-tag">ODS · 原始层</div>
        <div class="layer-main">{{ ods.total }}</div>
        <div class="layer-sub">原始采集记录</div>
        <div class="layer-bar"><div class="layer-bar-fill" :style="{ width: processedPct + '%' }"></div></div>
        <div class="muted" style="font-size:12px;">已清洗 {{ ods.processed }} · 待处理 {{ ods.unprocessed }}</div>
      </div>
      <div class="layer-arrow">→</div>
      <div class="card layer-card dwd">
        <div class="layer-tag">DWD · 明细层</div>
        <div class="layer-main">{{ dwd.jobs }}</div>
        <div class="layer-sub">岗位明细</div>
        <div class="muted" style="font-size:12px;">政策资讯 {{ dwd.articles }} 篇</div>
      </div>
      <div class="layer-arrow">→</div>
      <div class="card layer-card dws">
        <div class="layer-tag">DWS · 汇总层</div>
        <div class="layer-main">{{ dws.location_dist?.length || 0 }}</div>
        <div class="layer-sub">城市维度汇总</div>
        <div class="muted" style="font-size:12px;">近 14 天趋势 {{ dws.daily_trend?.length || 0 }} 天</div>
      </div>
    </div>

    <!-- DWS 趋势 -->
    <div class="card">
      <div class="card-header"><span class="card-title">DWS · 近 14 天入库趋势</span></div>
      <div ref="trendRef" style="height:300px;"></div>
      <div v-if="!dws.daily_trend?.length" class="empty-state">暂无每日汇总数据</div>
    </div>

    <div style="display:grid;grid-template-columns:1fr 1fr;gap:24px;">
      <div class="card">
        <div class="card-header"><span class="card-title">DWD · 岗位城市分布 Top10</span></div>
        <div ref="cityRef" style="height:320px;"></div>
      </div>
      <div class="card">
        <div class="card-header"><span class="card-title">DWD · 岗位类别分布</span></div>
        <div ref="catRef" style="height:320px;"></div>
      </div>
      <div class="card">
        <div class="card-header"><span class="card-title">DWD · 薪资区间分布</span></div>
        <div ref="salaryRef" style="height:300px;"></div>
      </div>
      <div class="card">
        <div class="card-header"><span class="card-title">DWD · 学历要求分布</span></div>
        <div ref="eduRef" style="height:300px;"></div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted, nextTick } from 'vue'
import * as echarts from 'echarts'
import api from '../../api'
import { chartColors, chartPalette, chartBaseOption } from '../../utils/chartTheme'

const ods = ref<any>({ total: 0, processed: 0, unprocessed: 0 })
const dwd = ref<any>({ jobs: 0, articles: 0, city_dist: [], category_dist: [], education_dist: [], salary_dist: [] })
const dws = ref<any>({ daily_trend: [], location_dist: [] })

const processedPct = ref(0)

const trendRef = ref<HTMLDivElement>()
const cityRef = ref<HTMLDivElement>()
const catRef = ref<HTMLDivElement>()
const salaryRef = ref<HTMLDivElement>()
const eduRef = ref<HTMLDivElement>()
const charts: echarts.ECharts[] = []

function pie(el: HTMLDivElement | undefined, data: any[], name: string) {
  if (!el) return
  const c = echarts.init(el); charts.push(c)
  c.setOption({
    tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
    legend: { type: 'scroll', bottom: 0, textStyle: { color: chartColors.textSecondary } },
    color: chartPalette().concat([chartColors.success, chartColors.textTertiary]),
    series: [{
      name, type: 'pie', radius: ['38%', '66%'], center: ['50%', '46%'],
      avoidLabelOverlap: true,
      itemStyle: { borderColor: '#fff', borderWidth: 2 },
      label: { color: chartColors.textSecondary, formatter: '{b}\n{c}' },
      data,
    }],
  })
}

function bar(el: HTMLDivElement | undefined, data: any[], color: string, horizontal = false) {
  if (!el) return
  const c = echarts.init(el); charts.push(c)
  const cats = data.map(d => d.name)
  const vals = data.map(d => d.value)
  const catAxis = { type: 'category', data: cats, axisLine: { lineStyle: { color: chartColors.border } }, axisLabel: { color: chartColors.textTertiary } }
  const valAxis = { type: 'value', axisLine: { show: false }, splitLine: { lineStyle: { color: chartColors.borderLight } }, axisLabel: { color: chartColors.textTertiary } }
  c.setOption({
    ...chartBaseOption(),
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    xAxis: horizontal ? valAxis : catAxis,
    yAxis: horizontal ? { ...catAxis, data: cats } : valAxis,
    series: [{ type: 'bar', data: vals, barWidth: '52%', itemStyle: { color, borderRadius: horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0] } }],
  })
}

function renderTrend() {
  if (!trendRef.value) return
  const c = echarts.init(trendRef.value); charts.push(c)
  const t = dws.value.daily_trend || []
  c.setOption({
    ...chartBaseOption(),
    legend: { data: ['入库记录', '成功', '失败'], textStyle: { color: chartColors.textSecondary } },
    xAxis: { type: 'category', data: t.map((x: any) => x.date), axisLine: { lineStyle: { color: chartColors.border } }, axisLabel: { color: chartColors.textTertiary } },
    yAxis: { type: 'value', axisLine: { show: false }, splitLine: { lineStyle: { color: chartColors.borderLight } }, axisLabel: { color: chartColors.textTertiary } },
    series: [
      { name: '入库记录', type: 'line', smooth: true, data: t.map((x: any) => x.new_records), itemStyle: { color: chartColors.vermilion }, areaStyle: { opacity: 0.08 } },
      { name: '成功', type: 'line', smooth: true, data: t.map((x: any) => x.success), itemStyle: { color: chartColors.success } },
      { name: '失败', type: 'line', smooth: true, data: t.map((x: any) => x.fail), itemStyle: { color: chartColors.danger } },
    ],
  })
}

async function fetchData() {
  const res: any = await api.get('/api/v1/dashboard/warehouse')
  const d = res.data || {}
  ods.value = d.ods || ods.value
  dwd.value = d.dwd || dwd.value
  dws.value = d.dws || dws.value
  processedPct.value = ods.value.total > 0 ? Math.round((ods.value.processed / ods.value.total) * 100) : 0
  await nextTick()
  renderTrend()
  bar(cityRef.value, dwd.value.city_dist || [], chartColors.info, true)
  pie(catRef.value, dwd.value.category_dist || [], '岗位类别')
  bar(salaryRef.value, dwd.value.salary_dist || [], chartColors.gold)
  pie(eduRef.value, dwd.value.education_dist || [], '学历要求')
}

function onResize() { charts.forEach(c => c.resize()) }

onMounted(() => { fetchData(); window.addEventListener('resize', onResize) })
onUnmounted(() => { window.removeEventListener('resize', onResize); charts.forEach(c => c.dispose()) })
</script>

<style scoped>
.layer-grid { display: flex; align-items: stretch; gap: 12px; margin-bottom: 24px; }
.layer-card { flex: 1; }
.layer-arrow { display: flex; align-items: center; font-size: 26px; color: var(--text-tertiary); }
.layer-tag { font-size: 12px; font-weight: 600; padding: 2px 8px; border-radius: 4px; display: inline-block; margin-bottom: 10px; }
.layer-card.ods .layer-tag { background: #fae6e0; color: var(--accent-vermilion, #C23B22); }
.layer-card.dwd .layer-tag { background: #e7eef4; color: var(--info, #5A7B9A); }
.layer-card.dws .layer-tag { background: #eaf0e4; color: var(--success, #6B8E5A); }
.layer-main { font-size: 30px; font-weight: 700; color: var(--text-primary); }
.layer-sub { font-size: 13px; color: var(--text-secondary); margin-bottom: 8px; }
.layer-bar { height: 6px; background: var(--border-light, #EDECE8); border-radius: 4px; overflow: hidden; margin: 6px 0; }
.layer-bar-fill { height: 100%; background: var(--accent-vermilion, #C23B22); border-radius: 4px; }
</style>
