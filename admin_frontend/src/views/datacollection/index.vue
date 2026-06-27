<template>
  <div class="datacollection-page">
    <div class="card scheduler-bar">
      <div class="scheduler-info">
        <span class="card-title">定时采集调度</span>
        <span class="scheduler-meta">
          <span class="status-dot" :class="sched.running && sched.enabled ? '' : 'warning'"></span>
          {{ sched.running ? (sched.enabled ? `已启用 · 每 ${sched.tick_minutes} 分钟轮询，按数据源频率自动采集` : '调度器在运行，但自动采集已关闭') : '调度器未运行' }}
        </span>
      </div>
      <div class="scheduler-actions">
        <button class="btn btn-text btn-sm" @click="runNow" :disabled="schedBusy">立即轮询</button>
        <button class="btn btn-sm" :class="sched.enabled ? 'btn-secondary' : 'btn-primary'" @click="toggleScheduler" :disabled="schedBusy">
          {{ sched.enabled ? '关闭自动采集' : '开启自动采集' }}
        </button>
      </div>
    </div>

    <div class="card">
      <div class="card-header">
        <span class="card-title">配置数据源</span>
      </div>
      <form @submit.prevent="addSource" style="display:grid;grid-template-columns:2fr 3fr 1fr 1fr auto;gap:12px;align-items:end;">
        <div class="form-group" style="margin:0;">
          <label class="form-label">名称</label>
          <input v-model="newSource.name" class="form-input" placeholder="如：四川省教育厅" />
        </div>
        <div class="form-group" style="margin:0;">
          <label class="form-label">URL</label>
          <input v-model="newSource.url" class="form-input" placeholder="https://edu.sc.gov.cn/..." />
        </div>
        <div class="form-group" style="margin:0;">
          <label class="form-label">类型</label>
          <select v-model="newSource.scraper_type" class="form-input">
            <option value="static">静态页面</option>
            <option value="api">API</option>
            <option value="rss">RSS</option>
          </select>
        </div>
        <div class="form-group" style="margin:0;">
          <label class="form-label">频率</label>
          <select v-model="newSource.frequency" class="form-input">
            <option value="hourly">每小时</option>
            <option value="daily">每天</option>
            <option value="weekly">每周</option>
            <option value="manual">仅手动</option>
          </select>
        </div>
        <button type="submit" class="btn btn-primary">添加</button>
      </form>
    </div>

    <div class="card" style="padding:0;margin-top:24px;">
      <table class="data-table">
        <thead>
          <tr>
            <th>名称</th>
            <th>URL</th>
            <th>类型</th>
            <th>频率</th>
            <th>状态</th>
            <th>最后运行</th>
            <th>下次到期</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="source in sources" :key="source.id">
            <td><strong>{{ source.name }}</strong></td>
            <td style="max-width:300px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-family:var(--font-sans);font-size:13px;">{{ source.url }}</td>
            <td>{{ source.scraper_type }}</td>
            <td>{{ freqLabels[source.frequency] }}</td>
            <td>
              <span class="status-dot" :class="source.status === 'active' ? '' : 'inactive'"></span>
              {{ source.status === 'active' ? '运行中' : '已暂停' }}
            </td>
            <td style="font-size:13px;color:var(--text-tertiary);">{{ formatDate(source.last_run_at) }}</td>
            <td style="font-size:13px;color:var(--text-tertiary);">{{ source.frequency === 'manual' ? '仅手动' : formatDate(source.next_due_at) }}</td>
            <td>
              <button class="btn btn-text btn-sm" @click="scrapeSource(source.id)">采集</button>
              <button class="btn btn-text btn-sm" @click="deleteSource(source.id)">删除</button>
            </td>
          </tr>
          <tr v-if="sources.length === 0">
            <td colspan="8" style="text-align:center;color:var(--text-tertiary);padding:48px;">暂无数据源，请添加</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="card" style="margin-top:24px;">
      <div class="card-header">
        <span class="card-title">采集任务记录</span>
      </div>
      <table class="data-table">
        <thead>
          <tr><th>任务ID</th><th>状态</th><th>发现记录</th><th>插入记录</th><th>开始时间</th><th>结束时间</th></tr>
        </thead>
        <tbody>
          <tr v-for="task in tasks" :key="task.id">
            <td>{{ task.id }}</td>
            <td>
              <span class="status-dot" 
                :class="task.status === 'success' ? '' : task.status === 'failed' ? 'danger' : 'warning'">
              </span>
              {{ task.status === 'success' ? '成功' : task.status === 'failed' ? '失败' : '运行中' }}
            </td>
            <td>{{ task.records_found }}</td>
            <td>{{ task.records_inserted }}</td>
            <td style="font-size:13px;color:var(--text-tertiary);">{{ formatDate(task.started_at) }}</td>
            <td style="font-size:13px;color:var(--text-tertiary);">{{ formatDate(task.finished_at) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import api from '../../api'
import type { DataSource } from '../../types'

const sources = ref<DataSource[]>([])
const tasks = ref<any[]>([])
const newSource = reactive({
  name: '',
  url: '',
  scraper_type: 'static',
  frequency: 'daily',
})

const freqLabels: Record<string, string> = { hourly: '每小时', daily: '每天', weekly: '每周', manual: '仅手动' }

const sched = ref<{ running: boolean; enabled: boolean; tick_minutes: number }>({ running: false, enabled: false, tick_minutes: 10 })
const schedBusy = ref(false)

async function fetchScheduler() {
  try {
    const res: any = await api.get('/api/v1/datacollection/scheduler/status')
    sched.value = res.data || sched.value
  } catch {}
}

async function toggleScheduler() {
  schedBusy.value = true
  try {
    const res: any = await api.post('/api/v1/datacollection/scheduler/toggle', { enabled: !sched.value.enabled })
    sched.value = res.data || sched.value
  } catch {} finally { schedBusy.value = false }
}

async function runNow() {
  schedBusy.value = true
  try {
    await api.post('/api/v1/datacollection/scheduler/run-now')
    fetchTasks(); fetchSources()
  } catch {} finally { schedBusy.value = false }
}

async function fetchSources() {
  try {
    const res: any = await api.get('/api/v1/datacollection/sources')
    sources.value = res.data || []
  } catch { sources.value = [] }
}

async function fetchTasks() {
  try {
    const res: any = await api.get('/api/v1/datacollection/tasks', { params: { page: 1, page_size: 20 } })
    tasks.value = res.data?.items || []
  } catch {}
}

async function addSource() {
  if (!newSource.name || !newSource.url) return
  try {
    await api.post('/api/v1/datacollection/sources', { ...newSource })
    newSource.name = ''
    newSource.url = ''
    fetchSources()
  } catch {}
}

async function scrapeSource(id: number) {
  try {
    await api.post(`/api/v1/datacollection/sources/${id}/scrape`)
    fetchTasks()
    fetchSources()
  } catch {}
}

async function deleteSource(id: number) {
  try {
    await api.delete(`/api/v1/datacollection/sources/${id}`)
    fetchSources()
  } catch {}
}

function formatDate(d?: string | null) { return d ? d.slice(0, 16).replace('T', ' ') : '-' }

onMounted(() => { fetchSources(); fetchTasks(); fetchScheduler() })
</script>

<style scoped>
.scheduler-bar {
  display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap;
}
.scheduler-info { display: flex; flex-direction: column; gap: 4px; }
.scheduler-meta { font-size: 13px; color: var(--text-tertiary); }
.scheduler-actions { display: flex; gap: 8px; align-items: center; }
</style>
