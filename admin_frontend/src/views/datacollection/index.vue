<template>
  <div class="datacollection-page">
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
          </select>
        </div>
        <button type="submit" class="btn btn-primary" :disabled="collecting">添加并采集</button>
      </form>
    </div>

    <div class="card process-card" style="margin-top:24px;" v-if="processSteps.length || collecting">
      <div class="card-header">
        <span class="card-title">Agent 采集过程</span>
        <span class="process-subtitle">{{ activeProcessName || '等待任务' }}</span>
      </div>
      <div class="process-list">
        <div v-for="(step, idx) in processSteps" :key="idx" class="process-step" :class="step.status">
          <span class="process-dot"></span>
          <div class="process-body">
            <div class="process-title">{{ step.title }}</div>
            <div class="process-detail" v-if="step.detail">{{ step.detail }}</div>
          </div>
          <span class="process-time">{{ formatTime(step.time) }}</span>
        </div>
        <div v-if="collecting" class="process-step running">
          <span class="process-dot"></span>
          <div class="process-body">
            <div class="process-title">Agent 正在等待目标站响应</div>
            <div class="process-detail">不同站点速度不一样，请稍候。</div>
          </div>
        </div>
      </div>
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
            <td>
              <button class="btn btn-text btn-sm" @click="scrapeSource(source.id)" :disabled="collecting">采集</button>
              <button class="btn btn-text btn-sm" @click="deleteSource(source.id)">删除</button>
            </td>
          </tr>
          <tr v-if="sources.length === 0">
            <td colspan="7" style="text-align:center;color:var(--text-tertiary);padding:48px;">暂无数据源，请添加</td>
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
const processSteps = ref<any[]>([])
const collecting = ref(false)
const activeProcessName = ref('')
const newSource = reactive({
  name: '',
  url: '',
  scraper_type: 'static',
  frequency: 'daily',
})

const freqLabels: Record<string, string> = { hourly: '每小时', daily: '每天', weekly: '每周' }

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
  processSteps.value = [
    { status: 'running', title: '管理员提交新数据源', detail: `${newSource.name} | ${newSource.url}`, time: new Date().toISOString() },
  ]
  activeProcessName.value = newSource.name
  collecting.value = true
  try {
    const res: any = await api.post('/api/v1/datacollection/sources', { ...newSource })
    const sourceId = res.data?.id
    processSteps.value.push({ status: 'done', title: '数据源创建成功', detail: `source_id=${sourceId}`, time: new Date().toISOString() })
    newSource.name = ''
    newSource.url = ''
    await fetchSources()
    if (sourceId) {
      await scrapeSource(sourceId, true)
    }
  } catch (err: any) {
    processSteps.value.push({ status: 'failed', title: '数据源创建失败', detail: err?.response?.data?.detail || err?.message || '请求失败', time: new Date().toISOString() })
  } finally {
    collecting.value = false
  }
}

async function scrapeSource(id: number, append = false) {
  const source = sources.value.find(s => s.id === id)
  activeProcessName.value = source?.name || activeProcessName.value || `source_id=${id}`
  if (!append) {
    processSteps.value = [
      { status: 'running', title: '管理员触发采集', detail: activeProcessName.value, time: new Date().toISOString() },
    ]
    collecting.value = true
  }
  try {
    const res: any = await api.post(`/api/v1/datacollection/sources/${id}/scrape`)
    const steps = res.data?.steps || []
    processSteps.value = append ? [...processSteps.value, ...steps] : steps
    if (res.data?.auto_clean) {
      const c = res.data.auto_clean
      processSteps.value.push({
        status: 'done',
        title: '清洗统计',
        detail: `处理 ${c.total} 条，入库 ${c.cleaned} 条，跳过重复 ${c.duplicates_skipped} 条`,
        time: new Date().toISOString(),
      })
    }
    await fetchTasks()
    await fetchSources()
  } catch (err: any) {
    processSteps.value.push({ status: 'failed', title: '采集请求失败', detail: err?.response?.data?.detail || err?.message || '请求失败', time: new Date().toISOString() })
  } finally {
    collecting.value = false
  }
}

async function deleteSource(id: number) {
  try {
    await api.delete(`/api/v1/datacollection/sources/${id}`)
    fetchSources()
  } catch {}
}

function formatDate(d: string) { return d ? d.slice(0, 16).replace('T', ' ') : '-' }
function formatTime(d: string) { return d ? d.slice(11, 19) : '' }

onMounted(() => { fetchSources(); fetchTasks() })
</script>

<style scoped>
.process-card {
  border-left: 3px solid var(--primary);
}

.process-subtitle {
  color: var(--text-tertiary);
  font-size: 13px;
  margin-left: 12px;
}

.process-list {
  display: grid;
  gap: 12px;
}

.process-step {
  display: grid;
  grid-template-columns: 14px 1fr auto;
  gap: 10px;
  align-items: start;
  padding: 10px 0;
  border-bottom: 1px solid var(--border-light);
}

.process-step:last-child {
  border-bottom: 0;
}

.process-dot {
  width: 9px;
  height: 9px;
  margin-top: 5px;
  border-radius: 50%;
  background: var(--text-tertiary);
}

.process-step.done .process-dot {
  background: var(--success);
}

.process-step.running .process-dot {
  background: var(--primary);
  box-shadow: 0 0 0 4px rgba(122, 95, 68, 0.16);
}

.process-step.failed .process-dot {
  background: var(--danger);
}

.process-title {
  color: var(--text-primary);
  font-size: 14px;
  font-weight: 600;
}

.process-detail {
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.6;
  margin-top: 3px;
  word-break: break-all;
}

.process-time {
  color: var(--text-tertiary);
  font-size: 12px;
}
</style>
