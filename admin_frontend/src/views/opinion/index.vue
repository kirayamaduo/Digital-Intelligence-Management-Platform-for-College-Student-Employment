<template>
  <div class="opinion-page">
    <div class="row" style="justify-content:flex-end;align-items:center;margin-bottom:10px;gap:8px;">
      <select v-model.number="days" class="form-input" style="width:120px;" @change="load">
        <option :value="7">近 7 天</option>
        <option :value="14">近 14 天</option>
        <option :value="30">近 30 天</option>
      </select>
      <button class="btn btn-sm" :disabled="loading" @click="load">{{ loading ? '刷新中…' : '刷新' }}</button>
    </div>
    <p v-if="notice" class="notice" :class="{ error: noticeType === 'error' }">{{ notice }}</p>
    <p class="muted" style="margin:-6px 0 18px;font-size:13px;">
      基于就业讨论区消息做情感倾向、热点话题、风险预警分析，并可一键生成 AI 舆情研判。
    </p>

    <div class="stat-grid" style="margin-bottom:20px;">
      <div class="card stat-card"><div class="stat-value">{{ data.total_messages || 0 }}</div><div class="stat-label">分析消息数</div></div>
      <div class="card stat-card"><div class="stat-value" style="color:var(--success,#6b8e5a);">{{ data.positive_ratio || 0 }}%</div><div class="stat-label">正向情绪占比</div></div>
      <div class="card stat-card"><div class="stat-value" style="color:var(--danger,#c33);">{{ data.negative_ratio || 0 }}%</div><div class="stat-label">负向情绪占比</div></div>
      <div class="card stat-card"><div class="stat-value" style="color:var(--warning,#c07a1a);">{{ riskTotal }}</div><div class="stat-label">风险消息数</div></div>
    </div>

    <div style="display:grid;grid-template-columns:1fr 1fr;gap:20px;margin-bottom:20px;">
      <div class="card">
        <div class="card-header"><span class="card-title">情感分布</span></div>
        <div ref="sentimentRef" style="height:260px;"></div>
      </div>
      <div class="card">
        <div class="card-header"><span class="card-title">讨论热度趋势</span></div>
        <div ref="trendRef" style="height:260px;"></div>
      </div>
    </div>

    <div style="display:grid;grid-template-columns:1.2fr 1fr;gap:20px;margin-bottom:20px;">
      <div class="card">
        <div class="card-header"><span class="card-title">热点关键词</span></div>
        <div ref="wordRef" style="height:280px;"></div>
        <div v-if="!(data.keywords || []).length" class="empty-state">暂无足够讨论数据</div>
      </div>
      <div class="card">
        <div class="card-header"><span class="card-title">AI 舆情研判</span>
          <button class="btn btn-sm btn-primary" :disabled="analyzing" @click="analyze">{{ analyzing ? '研判中…' : '生成研判' }}</button>
        </div>
        <div v-if="aiSummary" class="ai-summary ai-markdown" v-html="renderAiMarkdown(aiSummary)"></div>
        <div v-else class="empty-state">点击「生成研判」，让 AI 基于当前数据输出就业心态判断与帮扶建议</div>
      </div>
    </div>

    <div class="card">
      <div class="card-header"><span class="card-title">高风险消息样本</span></div>
      <div v-if="!(data.flagged || []).length" class="empty-state">近段时间无风险消息</div>
      <div v-else class="table-scroll">
        <table class="data-table">
          <thead><tr><th>风险等级</th><th>类别</th><th>内容摘要</th><th>时间</th></tr></thead>
          <tbody>
            <tr v-for="(f, i) in data.flagged" :key="i">
              <td><span class="tag" :class="riskClass(f.risk_level)">{{ riskLabel(f.risk_level) }}</span></td>
              <td>{{ f.risk_category || '-' }}</td>
              <td style="max-width:420px;">{{ f.content }}</td>
              <td class="muted" style="font-size:12px;white-space:nowrap;">{{ formatTime(f.created_at) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted, nextTick, computed } from 'vue'
import * as echarts from 'echarts'
import 'echarts-wordcloud'
import api from '../../api'
import { bottomLegend, chartColors, chartGrid, pieSeriesLayout } from '../../utils/chartTheme'
import { renderAiMarkdown } from '../../utils/markdown'

const days = ref(7)
const data = ref<any>({})
const aiSummary = ref('')
const analyzing = ref(false)
const loading = ref(false)
const notice = ref('')
const noticeType = ref<'ok' | 'error'>('ok')

function showNotice(message: string, type: 'ok' | 'error' = 'ok') {
  notice.value = message
  noticeType.value = type
}

const sentimentRef = ref<HTMLDivElement>()
const trendRef = ref<HTMLDivElement>()
const wordRef = ref<HTMLDivElement>()
const charts: echarts.ECharts[] = []

const riskTotal = computed(() => Object.entries(data.value.risk || {}).reduce((s: number, [k, v]: any) => s + (k !== 'normal' ? Number(v) : 0), 0))

function riskLabel(l: string) { return ({ high: '高危', medium: '中危', low: '低危' } as any)[l] || l }
function riskClass(l: string) { return ({ high: 'tag-danger', medium: 'tag-warning', low: 'tag-info' } as any)[l] || 'tag-info' }
function formatTime(t: string) {
  if (!t) return '—'
  const d = new Date(t)
  return Number.isNaN(d.getTime()) ? t : d.toLocaleString('zh-CN', { hour12: false, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function render() {
  charts.forEach(c => c.dispose()); charts.length = 0
  const s = data.value.sentiment || {}
  if (sentimentRef.value) {
    const c = echarts.init(sentimentRef.value); charts.push(c)
    c.setOption({
      tooltip: { trigger: 'item' },
      legend: bottomLegend(['正向', '中性', '负向']),
      series: [{
        type: 'pie', ...pieSeriesLayout(),
        data: [
          { name: '正向', value: s.positive || 0, itemStyle: { color: chartColors.success } },
          { name: '中性', value: s.neutral || 0, itemStyle: { color: chartColors.info } },
          { name: '负向', value: s.negative || 0, itemStyle: { color: chartColors.danger } },
        ],
      }],
    })
  }
  if (trendRef.value) {
    const c = echarts.init(trendRef.value); charts.push(c)
    const t = data.value.trend || []
    c.setOption({
      tooltip: { trigger: 'axis' },
      grid: chartGrid({ top: 20, bottom: 34 }),
      xAxis: { type: 'category', data: t.map((x: any) => x.date.slice(5)) },
      yAxis: { type: 'value' },
      series: [{ type: 'line', smooth: true, data: t.map((x: any) => x.value),
        areaStyle: { color: 'rgba(90,123,154,0.18)' }, itemStyle: { color: '#5a7b9a' } }],
    })
  }
  if (wordRef.value) {
    const c = echarts.init(wordRef.value); charts.push(c)
    const palette = ['#C23B22', '#7B8D6E', '#5A7B9A', '#B8975A', '#6B8E5A']
    c.setOption({
      tooltip: { show: true },
      series: [{
        type: 'wordCloud', shape: 'circle', width: '95%', height: '95%',
        sizeRange: [14, 46], rotationRange: [-30, 30], gridSize: 8,
        textStyle: { color: () => palette[Math.floor(Math.random() * palette.length)] },
        data: (data.value.keywords || []).map((x: any) => ({ name: x.name, value: x.value })),
      }],
    })
  }
}

async function load() {
  loading.value = true
  try {
    const res: any = await api.get('/api/v1/admin/opinion', { params: { days: days.value } })
    data.value = res.data || {}
    await nextTick()
    render()
    showNotice('舆情数据已刷新')
  } catch (e: any) {
    showNotice(e?.response?.data?.detail || '舆情数据刷新失败', 'error')
  } finally {
    loading.value = false
  }
}

async function analyze() {
  analyzing.value = true
  try {
    const res: any = await api.post('/api/v1/admin/opinion/analyze', {}, { params: { days: days.value } })
    aiSummary.value = res.data?.summary || '暂无研判结果'
    showNotice('AI 研判已生成')
  } catch (e: any) {
    showNotice(e?.response?.data?.detail || 'AI 研判失败', 'error')
  } finally {
    analyzing.value = false
  }
}

function onResize() { charts.forEach(c => c.resize()) }
onMounted(() => { load(); window.addEventListener('resize', onResize) })
onUnmounted(() => { window.removeEventListener('resize', onResize); charts.forEach(c => c.dispose()) })
</script>

<style scoped>
.data-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.data-table th, .data-table td { padding: 10px 12px; border-bottom: 1px solid var(--border-light); text-align: left; }
.data-table th { font-size: 12px; color: var(--text-tertiary); font-weight: 600; }
.ai-summary { max-height: 280px; overflow-y: auto; font-size: 14px; line-height: 1.8; color: var(--text-secondary); padding: 4px 2px; }
.table-scroll { max-height: 320px; overflow-y: auto; }
.notice { margin: 0 0 12px; padding: 10px 12px; border: 1px solid var(--success); color: var(--success); background: rgba(74, 124, 89, 0.08); font-size: 13px; }
.notice.error { border-color: var(--danger); color: var(--danger); background: rgba(168, 75, 47, 0.08); }
.tag-danger { background: rgba(200,60,60,0.12); color: var(--danger, #c33); }
.tag-warning { background: rgba(192,122,26,0.14); color: var(--warning, #c07a1a); }
.tag-info { background: rgba(90,123,154,0.14); color: var(--info, #5a7b9a); }
</style>
