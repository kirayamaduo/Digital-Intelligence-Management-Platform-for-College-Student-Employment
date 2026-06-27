<template>
  <div class="dashboard-page">
    <!-- 统计卡片 -->
    <div class="stat-grid">
      <div v-for="stat in stats" :key="stat.label" class="card stat-card" style="text-align:center;padding:24px">
        <div class="stat-value">{{ stat.value }}</div>
        <div class="stat-label">{{ stat.label }}</div>
      </div>
    </div>

    <div style="display:grid;grid-template-columns:1fr 1fr;gap:24px;">
      <!-- 采集趋势图 -->
      <div class="card">
        <div class="card-header">
          <span class="card-title">近30天采集趋势</span>
        </div>
        <div ref="trendChartRef" style="height:300px;"></div>
      </div>
      <!-- 地域分布图 -->
      <div class="card">
        <div class="card-header">
          <span class="card-title">岗位地域分布</span>
        </div>
        <div ref="locationChartRef" style="height:300px;"></div>
      </div>
    </div>

    <!-- 全站公告广播 -->
    <div class="card">
      <div class="card-header">
        <span class="card-title">发布全站公告</span>
        <span class="muted" style="font-size:12px;">将以站内消息推送给所有用户</span>
      </div>
      <div class="row" style="flex-wrap:nowrap;gap:12px;align-items:flex-start;">
        <input v-model="bc.title" class="form-input" style="flex:1;" placeholder="公告标题，如：系统将于今晚维护" />
        <input v-model="bc.link" class="form-input" style="flex:1;" placeholder="跳转路径（可选），如 /home" />
        <button class="btn btn-primary" @click="sendBroadcast" :disabled="bcLoading || !bc.title.trim()">{{ bcLoading ? '发送中…' : '发布' }}</button>
      </div>
      <textarea v-model="bc.content" class="form-input" rows="2" style="margin-top:10px;" placeholder="公告内容（可选）"></textarea>
      <p v-if="bcMsg" :style="{ color: bcOk ? 'var(--success)' : 'var(--danger)' }" style="margin-top:8px;font-size:13px;">{{ bcMsg }}</p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import * as echarts from 'echarts'
import api from '../../api'
import { chartColors } from '../../utils/chartTheme'

const stats = ref([
  { label: '总用户数', value: '-' },
  { label: '今日活跃', value: '-' },
  { label: '岗位数据', value: '-' },
  { label: '政策文章', value: '-' },
  { label: '聊天消息', value: '-' },
  { label: '待审核', value: '-' },
  { label: '数字员工', value: '-' },
  { label: '活跃采集', value: '-' },
])

const trendChartRef = ref<HTMLDivElement>()
const locationChartRef = ref<HTMLDivElement>()
let trendChart: echarts.ECharts | null = null
let locationChart: echarts.ECharts | null = null

async function fetchStats() {
  try {
    const res: any = await api.get('/api/v1/dashboard/stats')
    const d = res.data
    stats.value = [
      { label: '总用户数', value: d.total_users },
      { label: '今日活跃', value: d.active_users_today },
      { label: '岗位数据', value: d.total_jobs },
      { label: '政策文章', value: d.total_articles },
      { label: '聊天消息', value: d.total_chat_messages },
      { label: '待审核', value: d.pending_moderation },
      { label: '数字员工', value: d.total_agents },
      { label: '活跃采集', value: d.active_collections },
    ]
  } catch (e) {
    // Use mock data if API not available
    stats.value = [
      { label: '总用户数', value: '0' },
      { label: '今日活跃', value: '0' },
      { label: '岗位数据', value: '0' },
      { label: '政策文章', value: '0' },
      { label: '聊天消息', value: '0' },
      { label: '待审核', value: '0' },
      { label: '数字员工', value: '0' },
      { label: '活跃采集', value: '0' },
    ]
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

async function fetchTrend() {
  try {
    const res: any = await api.get('/api/v1/dashboard/collection-trend')
    if (trendChart && res.data?.length) {
      trendChart.setOption({
        xAxis: { data: res.data.map((d: any) => d.date) },
        series: [
          { name: '成功', data: res.data.map((d: any) => d.success), type: 'line' },
          { name: '失败', data: res.data.map((d: any) => d.fail), type: 'line' },
        ]
      })
    }
  } catch {}
}

async function fetchLocationStats() {
  try {
    const res: any = await api.get('/api/v1/dashboard/location-stats')
    if (locationChart && res.data?.length) {
      locationChart.setOption({
        xAxis: { data: res.data.map((d: any) => d.city) },
        series: [{ data: res.data.map((d: any) => d.count), type: 'bar' }]
      })
    }
  } catch {}
}

onMounted(() => {
  fetchStats()
  
  if (trendChartRef.value) {
    trendChart = echarts.init(trendChartRef.value)
    trendChart.setOption({
      tooltip: { trigger: 'axis' },
      legend: { data: ['成功', '失败'] },
      grid: { left: '3%', right: '4%', bottom: '3%', containLabel: true },
      xAxis: { type: 'category', data: [], axisLine: { lineStyle: { color: chartColors.border } } },
      yAxis: { type: 'value', axisLine: { show: false }, splitLine: { lineStyle: { color: chartColors.borderLight } } },
      series: [
        { name: '成功', type: 'line', smooth: true, data: [], lineStyle: { color: chartColors.success }, itemStyle: { color: chartColors.success } },
        { name: '失败', type: 'line', smooth: true, data: [], lineStyle: { color: chartColors.vermilion }, itemStyle: { color: chartColors.vermilion } },
      ],
    })
    fetchTrend()
  }

  if (locationChartRef.value) {
    locationChart = echarts.init(locationChartRef.value)
    locationChart.setOption({
      tooltip: { trigger: 'axis' },
      grid: { left: '3%', right: '4%', bottom: '3%', containLabel: true },
      xAxis: { type: 'category', data: [], axisLine: { lineStyle: { color: chartColors.border } } },
      yAxis: { type: 'value', axisLine: { show: false }, splitLine: { lineStyle: { color: chartColors.borderLight } } },
      series: [{ type: 'bar', data: [], itemStyle: { color: chartColors.info }, barWidth: '40%' }],
    })
    fetchLocationStats()
  }
})

onUnmounted(() => {
  trendChart?.dispose()
  locationChart?.dispose()
})
</script>
