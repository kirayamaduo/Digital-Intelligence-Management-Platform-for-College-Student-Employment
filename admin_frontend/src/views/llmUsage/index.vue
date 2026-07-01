<template>
  <div class="llm-usage-page">
    <h2 class="section-title">Token 用量统计</h2>
    <p class="muted" style="margin:-6px 0 18px;font-size:13px;">
      统计近 {{ days }} 天 LLM API 调用量与估算成本（基于官方单价近似值，仅供运营参考）。
    </p>

    <div class="stat-grid" style="margin-bottom:24px;">
      <div class="card stat-card">
        <div class="stat-value">{{ summary.calls }}</div>
        <div class="stat-label">API 调用次数</div>
      </div>
      <div class="card stat-card">
        <div class="stat-value">{{ formatNum(summary.total_tokens) }}</div>
        <div class="stat-label">总 Token</div>
        <div class="muted" style="font-size:11px;margin-top:4px;">入 {{ formatNum(summary.prompt_tokens) }} · 出 {{ formatNum(summary.completion_tokens) }}</div>
      </div>
      <div class="card stat-card">
        <div class="stat-value">¥{{ summary.cost_yuan.toFixed(4) }}</div>
        <div class="stat-label">估算成本</div>
      </div>
    </div>

    <div class="card" style="margin-bottom:24px;">
      <div class="card-header"><span class="card-title">每日 Token 趋势</span></div>
      <div ref="trendRef" style="height:280px;"></div>
      <div v-if="!daily.length" class="empty-state">暂无调用记录，配置 API Key 后使用 AI 功能即可产生数据</div>
    </div>

    <div style="display:grid;grid-template-columns:1fr 1fr;gap:24px;margin-bottom:24px;">
      <div class="card">
        <div class="card-header"><span class="card-title">按模型提供商</span></div>
        <div ref="providerRef" style="height:260px;"></div>
      </div>
      <div class="card">
        <div class="card-header"><span class="card-title">按业务场景</span></div>
        <div ref="sourceRef" style="height:260px;"></div>
      </div>
    </div>

    <div class="card">
      <div class="card-header"><span class="card-title">最近调用记录</span></div>
      <div v-if="!recent.length" class="empty-state">暂无记录</div>
      <table v-else class="data-table">
        <thead>
          <tr>
            <th>时间</th><th>用户</th><th>场景</th><th>模型</th>
            <th>入 Token</th><th>出 Token</th><th>合计</th><th>成本(¥)</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in recent" :key="r.id">
            <td class="muted" style="font-size:12px;white-space:nowrap;">{{ formatTime(r.created_at) }}</td>
            <td>{{ r.user }}</td>
            <td><span class="tag tag-info">{{ r.source_label }}</span></td>
            <td class="muted" style="font-size:12px;">{{ r.provider }}/{{ r.model }}</td>
            <td>{{ r.prompt_tokens }}</td>
            <td>{{ r.completion_tokens }}</td>
            <td><strong>{{ r.total_tokens }}</strong></td>
            <td>{{ r.cost_yuan.toFixed(6) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted, nextTick } from 'vue'
import * as echarts from 'echarts'
import api from '../../api'
import { bottomLegend, chartColors, chartGrid, chartPalette, chartBaseOption, pieSeriesLayout, topLegend } from '../../utils/chartTheme'

const days = ref(14)
const summary = ref({ calls: 0, prompt_tokens: 0, completion_tokens: 0, total_tokens: 0, cost_yuan: 0 })
const daily = ref<any[]>([])
const recent = ref<any[]>([])

const trendRef = ref<HTMLDivElement>()
const providerRef = ref<HTMLDivElement>()
const sourceRef = ref<HTMLDivElement>()
const charts: echarts.ECharts[] = []

function formatNum(n: number) {
  if (n >= 1_000_000) return (n / 1_000_000).toFixed(2) + 'M'
  if (n >= 1000) return (n / 1000).toFixed(1) + 'K'
  return String(n)
}

function formatTime(t: string) {
  if (!t) return '—'
  const d = new Date(t)
  return Number.isNaN(d.getTime()) ? t : d.toLocaleString('zh-CN', { hour12: false, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function renderCharts(data: any) {
  charts.forEach(c => c.dispose())
  charts.length = 0

  if (trendRef.value && data.daily?.length) {
    const c = echarts.init(trendRef.value)
    charts.push(c)
    c.setOption({
      ...chartBaseOption(),
      tooltip: { trigger: 'axis' },
      legend: topLegend(['Token', '成本(¥)']),
      grid: chartGrid({ left: 52, right: 52, top: 56, bottom: 36 }),
      xAxis: { type: 'category', data: data.daily.map((d: any) => d.date.slice(5)) },
      yAxis: [
        { type: 'value', name: 'Token' },
        { type: 'value', name: '¥', splitLine: { show: false } },
      ],
      series: [
        { name: 'Token', type: 'bar', data: data.daily.map((d: any) => d.total_tokens), itemStyle: { color: chartColors.vermilion } },
        { name: '成本(¥)', type: 'line', yAxisIndex: 1, data: data.daily.map((d: any) => d.cost_yuan), itemStyle: { color: chartColors.gold } },
      ],
    })
  }

  const pie = (el: HTMLDivElement | undefined, items: any[], nameKey: string) => {
    if (!el || !items.length) return
    const palette = chartPalette()
    const c = echarts.init(el)
    charts.push(c)
    c.setOption({
      ...chartBaseOption(),
      tooltip: { trigger: 'item' },
      legend: bottomLegend(items.map((x) => x[nameKey] || x.provider || x.label)),
      series: [{
        type: 'pie', ...pieSeriesLayout(),
        data: items.map((x, i) => ({
          name: x[nameKey] || x.provider || x.label,
          value: x.total_tokens,
          itemStyle: { color: palette[i % palette.length] },
        })),
      }],
    })
  }

  pie(providerRef.value, data.by_provider || [], 'provider')
  pie(sourceRef.value, (data.by_source || []).map((s: any) => ({ ...s, name: s.label })), 'name')
}

async function load() {
  try {
    const res: any = await api.get('/api/v1/admin/llm-usage/overview', { params: { days: days.value } })
    const data = res.data || {}
    summary.value = data.summary || summary.value
    daily.value = data.daily || []
    recent.value = data.recent || []
    await nextTick()
    renderCharts(data)
  } catch { /* ignore */ }
}

function onResize() { charts.forEach(c => c.resize()) }

onMounted(() => {
  load()
  window.addEventListener('resize', onResize)
})
onUnmounted(() => {
  window.removeEventListener('resize', onResize)
  charts.forEach(c => c.dispose())
})
</script>

<style scoped>
.data-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.data-table th, .data-table td { padding: 10px 12px; border-bottom: 1px solid var(--border-light); text-align: left; }
.data-table th { font-size: 12px; color: var(--text-tertiary); font-weight: 600; }
</style>
