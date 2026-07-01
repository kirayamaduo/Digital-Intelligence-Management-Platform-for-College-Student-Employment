<template>
  <div class="datacollection-page">
    <div class="top-grid">
      <section class="card scheduler-card">
        <div>
          <p class="eyebrow">自动采集</p>
          <h2>数据源调度</h2>
          <p class="muted">
            <span class="status-dot" :class="sched.running && sched.enabled ? '' : 'warning'"></span>
            {{ schedulerText }}
          </p>
          <div v-if="sched.tick_running" class="poll-progress">
            <div class="poll-progress-line">
              <span :style="{ width: pollPercent + '%' }"></span>
            </div>
            <small>{{ pollProgressText }}</small>
          </div>
        </div>
        <div class="actions">
          <button class="btn btn-text btn-sm" @click="runNow" :disabled="schedBusy || sched.tick_running">
            {{ pollButtonText }}
          </button>
          <button class="btn btn-sm" :class="sched.enabled ? 'btn-secondary' : 'btn-primary'" @click="toggleScheduler" :disabled="schedBusy">
            {{ schedBusy ? '处理中...' : sched.enabled ? '关闭自动采集' : '开启自动采集' }}
          </button>
        </div>
      </section>

      <section class="card public-card">
        <div>
          <p class="eyebrow">公开站点测试</p>
          <h2>政府网站 Browser Harness</h2>
          <p class="muted">先测试公开站点能否渲染和解析，再决定是否加入数据源。</p>
        </div>
        <div class="actions">
          <button class="btn btn-primary btn-sm" @click="showProbe = true">测试站点</button>
          <button class="btn btn-text btn-sm" @click="seedGovernmentSources" :disabled="seedBusy">
            {{ seedBusy ? '导入中...' : '导入政府测试源' }}
          </button>
        </div>
      </section>
    </div>

    <p v-if="notice" class="notice" :class="{ error: noticeType === 'error' }">{{ notice }}</p>

    <section class="card source-card">
      <div class="card-header">
        <span class="card-title">配置数据源</span>
      </div>
      <form class="source-form" @submit.prevent="addSource">
        <div class="form-group">
          <label class="form-label">名称</label>
          <input v-model="newSource.name" class="form-input" placeholder="如：四川省教育厅" />
        </div>
        <div class="form-group url-field">
          <label class="form-label">URL</label>
          <input v-model="newSource.url" class="form-input" placeholder="https://edu.sc.gov.cn/..." />
        </div>
        <div class="form-group">
          <label class="form-label">采集方式</label>
          <select v-model="newSource.scraper_type" class="form-input">
            <option value="static">静态页面</option>
            <option value="browser_public">浏览器渲染公开页</option>
            <option value="api">API</option>
            <option value="rss">RSS</option>
            <option value="job">招聘页抽取</option>
            <option value="browser_job">浏览器渲染招聘页</option>
            <option value="mock_job">清洗演示数据</option>
          </select>
        </div>
        <div class="form-group" v-if="newSource.scraper_type === 'browser_public' || newSource.scraper_type === 'browser_job'">
          <label class="form-label">页数</label>
          <input v-model.number="newSource.max_pages" class="form-input" type="number" min="1" max="20" />
        </div>
        <div class="form-group">
          <label class="form-label">频率</label>
          <select v-model="newSource.frequency" class="form-input">
            <option value="hourly">每小时</option>
            <option value="daily">每天</option>
            <option value="weekly">每周</option>
            <option value="manual">仅手动</option>
          </select>
        </div>
        <div class="form-group">
          <label class="form-label">出站代理</label>
          <select v-model="newSource.proxy_mode" class="form-input">
            <option value="auto">自动（直连失败才走代理）</option>
            <option value="always">强制走代理</option>
            <option value="never">从不走代理</option>
          </select>
        </div>
        <button type="submit" class="btn btn-primary" :disabled="addBusy">
          {{ addBusy ? '正在检测站点…' : '添加' }}
        </button>
      </form>
      <p class="muted hint">
        提交后会先探测目标站点：需要登录的站点会被直接拒绝；检测到验证码/风控会自动触发 AI 反反爬工作流生成抓取配方；
        网络层不可达（疑似被目标按 IP 段屏蔽）仍会保存，但需要在「系统设置」配置出站代理后点击「重新检测」。
      </p>
    </section>

    <section class="card table-card">
      <div class="card-header">
        <span class="card-title">数据源</span>
        <button class="btn btn-text btn-sm" @click="fetchSources">刷新</button>
      </div>
      <table class="data-table">
        <thead>
          <tr>
            <th>名称</th>
            <th>URL</th>
            <th>方式</th>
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
            <td class="url-cell">{{ source.url }}</td>
            <td><span class="type-pill">{{ typeLabels[source.scraper_type] || source.scraper_type }}</span></td>
            <td>{{ freqLabels[source.frequency] || source.frequency }}</td>
            <td>
              <span class="status-dot" :class="sourceStatusClass(source)"></span>
              {{ sourceStatusText(source) }}
              <div v-if="source.last_failure_reason" class="source-hint">{{ source.last_failure_reason }}</div>
              <div v-else-if="source.last_fetch_via === 'relay'" class="source-hint">上次通过本机转发助手抓取成功</div>
            </td>
            <td class="muted">{{ formatDate(source.last_run_at) }}</td>
            <td class="muted">{{ nextRunText(source) }}</td>
            <td class="row-actions">
              <button class="btn btn-text btn-sm" @click="scrapeSource(source)">采集</button>
              <button class="btn btn-text btn-sm" :disabled="analyzeBusyId === source.id" @click="analyzeSource(source)">
                {{ analyzeBusyId === source.id ? '检测中...' : '重新检测' }}
              </button>
              <button class="btn btn-text btn-sm danger" @click="deleteSource(source.id)">删除</button>
            </td>
          </tr>
          <tr v-if="sources.length === 0">
            <td colspan="8" class="empty">暂无数据源，请添加或导入政府网站测试源</td>
          </tr>
        </tbody>
      </table>
    </section>

    <section class="card table-card">
      <div class="card-header">
        <span class="card-title">采集任务记录</span>
        <button class="btn btn-text btn-sm" @click="fetchTasks">刷新</button>
      </div>
      <table class="data-table">
        <thead>
          <tr>
            <th>任务ID</th>
            <th>状态</th>
            <th>发现</th>
            <th>入库</th>
            <th>开始时间</th>
            <th>结束时间</th>
            <th>异常</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="task in tasks" :key="task.id">
            <td>{{ task.id }}</td>
            <td>
              <span class="status-dot" :class="task.status === 'success' ? '' : task.status === 'failed' ? 'danger' : 'warning'"></span>
              {{ task.status === 'success' ? '成功' : task.status === 'failed' ? '失败' : '运行中' }}
            </td>
            <td>{{ task.records_found }}</td>
            <td>{{ task.records_inserted }}</td>
            <td class="muted">{{ formatDate(task.started_at) }}</td>
            <td class="muted">{{ formatDate(task.finished_at) }}</td>
            <td class="error-cell">{{ task.error_message || '-' }}</td>
          </tr>
          <tr v-if="tasks.length === 0">
            <td colspan="7" class="empty">暂无采集任务</td>
          </tr>
        </tbody>
      </table>
    </section>

    <div v-if="showProbe" class="modal-mask" @click.self="showProbe = false">
      <div class="probe-modal">
        <div class="modal-head">
          <div>
            <p class="eyebrow">Browser Harness</p>
            <h2>测试公开站点</h2>
          </div>
          <button class="btn btn-text btn-sm" @click="showProbe = false">关闭</button>
        </div>
        <div class="probe-form">
          <div class="form-group">
            <label class="form-label">URL</label>
            <input v-model="probeForm.url" class="form-input" placeholder="https://www.gov.cn/zhengce/" />
          </div>
          <div class="form-group page-count">
            <label class="form-label">测试页数</label>
            <input v-model.number="probeForm.max_pages" class="form-input" type="number" min="1" max="10" />
          </div>
          <button class="btn btn-primary" @click="probeBrowser" :disabled="probeBusy || !probeForm.url">
            {{ probeBusy ? '测试中...' : '开始测试' }}
          </button>
        </div>
        <div v-if="probeResult" class="probe-result" :class="{ failed: !probeResult.ok }">
          <strong>{{ probeResult.ok ? '可采集' : '暂不可采集' }}</strong>
          <span>{{ probeResult.ok ? `解析到 ${probeResult.articles_found} 条，采样 ${probeResult.pages_sampled}/${probeResult.pages_detected} 页` : probeResult.error }}</span>
        </div>
        <div v-if="probeResult?.classification || probeResult?.anti_crawl_action" class="probe-result" :class="{ failed: probeResult?.needs_anti_crawl }">
          <strong>反爬判断</strong>
          <span>{{ antiCrawlProbeText }}</span>
        </div>
        <div v-if="probeResult?.samples?.length" class="sample-list">
          <div v-for="item in probeResult.samples" :key="item.url || item.title" class="sample-item">
            <strong>{{ item.title }}</strong>
            <span>{{ item.url }}</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted, onUnmounted } from 'vue'
import api from '../../api'
import type { DataSource } from '../../types'
import { formatBeijingTime } from '../../utils/time'

const sources = ref<DataSource[]>([])
const tasks = ref<any[]>([])
const notice = ref('')
const noticeType = ref<'ok' | 'error'>('ok')
const seedBusy = ref(false)
const showProbe = ref(false)
const probeBusy = ref(false)
const probeForm = reactive({ url: 'https://www.gov.cn/zhengce/', max_pages: 3 })
const probeResult = ref<any>(null)
const antiCrawlProbeText = computed(() => {
  const result = probeResult.value || {}
  if (result.classification === 'missing_runtime') return '浏览器运行环境缺失，请先安装或修复 Playwright/Chromium'
  if (result.classification === 'parse_empty') return '页面可打开，但未识别到有效文章链接，需要补充解析规则'
  if (result.anti_crawl_action === 'allow_with_recipe') {
    return result.validation?.improved
      ? '疑似反爬，已触发反反爬工作流并验证有改善'
      : '疑似反爬，已生成反反爬方案，建议人工复核后入库'
  }
  if (result.classification === 'login_wall') return '站点需要登录，不适合自动公开采集'
  if (result.classification === 'network_unreachable') return '网络不可达，建议检查服务器出口或代理配置'
  if (result.classification === 'network_error') return '网络异常，建议重试或换代理'
  if (result.classification === 'anti_bot') return '疑似反爬，已进入配方生成流程'
  return result.ok ? '未发现明显反爬阻断' : '未触发反反爬工作流'
})

const newSource = reactive({
  name: '',
  url: '',
  scraper_type: 'static',
  frequency: 'daily',
  max_pages: 5,
  proxy_mode: 'auto',
})
const addBusy = ref(false)
const analyzeBusyId = ref<number | null>(null)

const freqLabels: Record<string, string> = { hourly: '每小时', daily: '每天', weekly: '每周', manual: '仅手动' }
const typeLabels: Record<string, string> = {
  static: '静态页面',
  api: 'API',
  rss: 'RSS',
  job: '招聘页抽取',
  real_job: '招聘页抽取',
  browser_public: '浏览器公开页',
  browser_harness: '浏览器公开页',
  browser_job: '浏览器招聘页',
  mock_job: '清洗演示',
}

const sched = ref<{
  running: boolean
  enabled: boolean
  tick_minutes: number
  tick_running?: boolean
  tick_progress?: { current?: number; total?: number; current_source?: string; mode?: string }
  last_tick_result?: any
}>({ running: false, enabled: false, tick_minutes: 10, tick_running: false })
const schedBusy = ref(false)
let schedulerPollTimer: number | undefined

const schedulerText = computed(() => {
  if (sched.value.tick_running) return '轮询正在后台运行，网络冷却中的数据源会自动跳过'
  if (!sched.value.running) return '调度器未运行'
  if (!sched.value.enabled) return '调度器运行中，自动采集已关闭'
  return `已启用，每 ${sched.value.tick_minutes} 分钟轮询到期数据源`
})
function isCoolingSource(source: DataSource) {
  if (!source.cooldown_until) return false
  const t = new Date(source.cooldown_until).getTime()
  return Number.isFinite(t) && t > Date.now()
}
function sourceStatusClass(source: DataSource) {
  if (source.status !== 'active') return 'inactive'
  if (isCoolingSource(source)) return 'warning'
  return ''
}
function sourceStatusText(source: DataSource) {
  if (source.status !== 'active') return '已暂停'
  if (isCoolingSource(source)) {
    const count = Number(source.consecutive_timeout_count || 0)
    return count > 0 ? `网络冷却 · 连续不可达 ${count} 次` : '网络冷却'
  }
  const badges: string[] = []
  if (source.network_profile === 'network_unreachable') badges.push('网络不可达，建议配置代理')
  if (source.has_scraper_recipe) badges.push('AI已生成反爬配方')
  return badges.length ? `运行中 · ${badges.join(' · ')}` : '运行中'
}
function nextRunText(source: DataSource) {
  if (isCoolingSource(source)) return `冷却至 ${formatDate(source.cooldown_until)}`
  if (source.frequency === 'manual') return '仅手动'
  return formatDate(source.next_due_at)
}
const pollCurrent = computed(() => Number(sched.value.tick_progress?.current || 0))
const pollTotal = computed(() => Number(sched.value.tick_progress?.total || sources.value.filter(item => item.status === 'active' && !isCoolingSource(item)).length || 0))
const pollPercent = computed(() => pollTotal.value > 0 ? Math.min(100, Math.round((pollCurrent.value / pollTotal.value) * 100)) : 0)
const pollProgressText = computed(() => {
  const source = sched.value.tick_progress?.current_source
  const base = `${pollCurrent.value}/${pollTotal.value || '-'}`
  return source ? `${base} · ${source}` : base
})
const pollButtonText = computed(() => sched.value.tick_running ? `轮询 ${pollCurrent.value}/${pollTotal.value || '-'}` : '立即轮询')

function showNotice(message: string, type: 'ok' | 'error' = 'ok') {
  notice.value = message
  noticeType.value = type
}

async function fetchScheduler() {
  try {
    const res: any = await api.get('/api/v1/datacollection/scheduler/status')
    sched.value = res.data || sched.value
  } catch {}
}

async function toggleScheduler() {
  schedBusy.value = true
  const nextEnabled = !sched.value.enabled
  sched.value.enabled = nextEnabled
  showNotice(nextEnabled ? '正在开启自动采集...' : '正在关闭自动采集...')
  try {
    const res: any = await api.post('/api/v1/datacollection/scheduler/toggle', { enabled: nextEnabled })
    sched.value = res.data || sched.value
    showNotice(nextEnabled ? '自动采集已开启' : '自动采集已关闭')
  } catch {
    sched.value.enabled = !nextEnabled
    showNotice('调度器状态更新失败', 'error')
  } finally {
    schedBusy.value = false
  }
}

async function runNow() {
  schedBusy.value = true
  sched.value.tick_running = true
  sched.value.tick_progress = {
    current: 0,
    total: sources.value.filter(item => item.status === 'active' && !isCoolingSource(item)).length,
    current_source: '',
    mode: 'all',
  }
  showNotice('调度轮询已提交，后台会处理可采集数据源，网络冷却中的源会跳过')
  try {
    const res: any = await api.post('/api/v1/datacollection/scheduler/run-now')
    sched.value = res.data || sched.value
    sched.value.tick_running = true
    showNotice(res.message || '调度轮询已在后台启动')
    fetchTasks()
    fetchSources()
  } catch {
    sched.value.tick_running = false
    showNotice('调度轮询失败', 'error')
  } finally {
    schedBusy.value = false
  }
}

async function seedGovernmentSources() {
  seedBusy.value = true
  try {
    const res: any = await api.post('/api/v1/datacollection/sources/seed-government-browser')
    showNotice(res.message || '政府公开站点已导入')
    await fetchSources()
  } catch {
    showNotice('政府公开站点导入失败', 'error')
  } finally {
    seedBusy.value = false
  }
}

async function probeBrowser() {
  probeBusy.value = true
  probeResult.value = null
  try {
    const res: any = await api.post('/api/v1/datacollection/sources/probe-browser', {
      url: probeForm.url,
      max_pages: probeForm.max_pages,
    })
    probeResult.value = res.data
  } catch {
    probeResult.value = { ok: false, error: '测试接口调用失败' }
  } finally {
    probeBusy.value = false
  }
}

async function fetchSources() {
  try {
    const res: any = await api.get('/api/v1/datacollection/sources')
    sources.value = res.data || []
  } catch {
    sources.value = []
    showNotice('数据源列表加载失败', 'error')
  }
}

async function fetchTasks() {
  try {
    const res: any = await api.get('/api/v1/datacollection/tasks', { params: { page: 1, page_size: 20 } })
    tasks.value = res.data?.items || []
  } catch {
    showNotice('任务记录加载失败', 'error')
  }
}

async function addSource() {
  if (!newSource.name || !newSource.url) return
  addBusy.value = true
  try {
    const payload: any = { ...newSource }
    delete payload.max_pages
    delete payload.proxy_mode
    payload.selector_config = { proxy_mode: newSource.proxy_mode }
    if (newSource.scraper_type === 'browser_public' || newSource.scraper_type === 'browser_job') {
      payload.selector_config.max_pages = Math.max(1, Math.min(Number(newSource.max_pages) || 5, 20))
    }
    const res: any = await api.post('/api/v1/datacollection/sources', payload)
    showNotice(res?.message || '数据源已添加')
    newSource.name = ''
    newSource.url = ''
    fetchSources()
  } catch (err: any) {
    showNotice(err?.response?.data?.detail || '数据源添加失败', 'error')
  } finally {
    addBusy.value = false
  }
}

async function analyzeSource(source: DataSource) {
  analyzeBusyId.value = source.id
  try {
    const res: any = await api.post(`/api/v1/datacollection/sources/${source.id}/analyze`)
    const trouble = res?.data?.suggest_disable || res?.data?.network_profile === 'network_unreachable'
    showNotice(`${source.name}：${res?.message || '重新检测完成'}`, trouble ? 'error' : 'ok')
    fetchSources()
  } catch (err: any) {
    showNotice(err?.response?.data?.detail || `${source.name} 重新检测失败`, 'error')
  } finally {
    analyzeBusyId.value = null
  }
}

async function scrapeSource(source: DataSource) {
  try {
    const res: any = await api.post(`/api/v1/datacollection/sources/${source.id}/scrape`)
    const data = res.data || {}
    const result = data.result || data
    const detail = result.error ? `，异常：${result.error}` : ''
    showNotice(`${source.name} 采集完成：发现 ${result.records_found ?? result.found ?? 0}，入库 ${result.records_inserted ?? result.inserted ?? 0}${detail}`, result.error ? 'error' : 'ok')
    fetchTasks()
    fetchSources()
  } catch {
    showNotice(`${source.name} 采集触发失败`, 'error')
  }
}

async function deleteSource(id: number) {
  try {
    await api.delete(`/api/v1/datacollection/sources/${id}`)
    showNotice('数据源已删除')
    fetchSources()
  } catch {
    showNotice('数据源删除失败', 'error')
  }
}

function formatDate(d?: string | null) {
  return formatBeijingTime(d)
}

onMounted(() => {
  fetchSources()
  fetchTasks()
  fetchScheduler()
  schedulerPollTimer = window.setInterval(() => {
    if (sched.value.tick_running) {
      fetchScheduler()
      fetchTasks()
      fetchSources()
    }
  }, 5000)
})

onUnmounted(() => {
  if (schedulerPollTimer) window.clearInterval(schedulerPollTimer)
})
</script>

<style scoped>
.datacollection-page {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.top-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 18px;
}

.scheduler-card,
.public-card {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
}

.eyebrow {
  margin: 0 0 4px;
  color: var(--text-tertiary);
  font-size: 12px;
}

h2 {
  margin: 0 0 8px;
  font-size: 20px;
  font-weight: 700;
}

.muted {
  color: var(--text-tertiary);
  font-size: 13px;
}

.poll-progress {
  width: min(360px, 42vw);
  margin-top: 10px;
}

.poll-progress-line {
  height: 6px;
  overflow: hidden;
  background: var(--border-light);
}

.poll-progress-line span {
  display: block;
  height: 100%;
  background: var(--accent-sage);
  transition: width 0.25s ease;
}

.poll-progress small {
  display: block;
  margin-top: 5px;
  color: var(--text-tertiary);
  font-size: 12px;
}

.actions,
.row-actions {
  display: flex;
  gap: 8px;
  align-items: center;
  white-space: nowrap;
}

.source-form {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 12px;
  align-items: end;
}

.source-form .form-group {
  margin: 0;
}

.hint {
  margin: 6px 0 0;
  line-height: 1.5;
}

.source-hint {
  max-width: 260px;
  margin-top: 4px;
  color: var(--text-tertiary);
  font-size: 12px;
  line-height: 1.45;
  white-space: normal;
}

.notice {
  margin: 0;
  padding: 10px 12px;
  border: 1px solid var(--success);
  color: var(--success);
  background: rgba(74, 124, 89, 0.08);
  font-size: 13px;
}

.notice.error {
  border-color: var(--danger);
  color: var(--danger);
  background: rgba(168, 75, 47, 0.08);
}

.table-card {
  padding: 0;
  overflow: hidden;
}

.table-card .card-header {
  padding: 18px 22px 10px;
}

.url-cell {
  max-width: 360px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
  color: var(--text-secondary);
}

.type-pill {
  display: inline-flex;
  align-items: center;
  min-height: 24px;
  padding: 0 8px;
  border: 1px solid var(--border);
  font-size: 12px;
  color: var(--text-secondary);
  background: var(--bg);
}

.danger {
  color: var(--danger);
}

.empty {
  text-align: center;
  color: var(--text-tertiary);
  padding: 40px;
}

.error-cell {
  max-width: 320px;
  color: var(--danger);
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.modal-mask {
  position: fixed;
  inset: 0;
  z-index: 50;
  display: grid;
  place-items: center;
  padding: 24px;
  background: rgba(32, 32, 32, 0.35);
}

.probe-modal {
  width: min(920px, 96vw);
  max-height: 86vh;
  overflow: auto;
  background: var(--surface, #fff);
  border: 1px solid var(--border-color);
  padding: 24px;
  box-shadow: 0 18px 50px rgba(0, 0, 0, 0.18);
}

.modal-head,
.probe-form {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px;
}

.probe-form {
  align-items: end;
  margin-top: 18px;
}

.probe-form .form-group {
  flex: 1;
  margin: 0;
}

.probe-form .page-count {
  max-width: 120px;
}

.probe-result {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-top: 18px;
  padding: 12px;
  color: var(--success);
  background: rgba(74, 124, 89, 0.08);
  border: 1px solid var(--success);
}

.probe-result.failed {
  color: var(--danger);
  background: rgba(168, 75, 47, 0.08);
  border-color: var(--danger);
}

.sample-list {
  display: grid;
  gap: 8px;
  margin-top: 14px;
}

.sample-item {
  display: grid;
  gap: 4px;
  padding: 10px 12px;
  border: 1px solid var(--border-light);
  background: var(--bg);
}

.sample-item span {
  overflow: hidden;
  color: var(--text-tertiary);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

@media (max-width: 1100px) {
  .top-grid,
  .source-form {
    grid-template-columns: 1fr;
  }

  .scheduler-card,
  .public-card {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
