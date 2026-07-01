<template>
  <div class="settings-page">
    <div class="card">
      <div class="card-header">
        <span class="card-title">系统设置</span>
      </div>
      <form @submit.prevent="saveSettings">
        <div class="form-group">
          <label class="form-label">系统名称</label>
          <input v-model="settings.system_name" class="form-input" />
        </div>
        <div class="form-group">
          <label class="form-label">默认 AI 模型</label>
          <select v-model="settings.api_provider" class="form-input" @change="onProviderChange">
            <option value="deepseek">DeepSeek 云端</option>
            <option value="kimi">Kimi / Moonshot 云端</option>
            <option value="ollama">Ollama 本地大模型</option>
          </select>
          <div class="provider-status">
            <span :style="{ color: settings.deepseek_key_set ? 'var(--success)' : 'var(--text-tertiary)' }">
              <span class="status-dot" :class="settings.deepseek_key_set ? '' : 'inactive'"></span>
              DeepSeek Key {{ settings.deepseek_key_set ? '已配置' : '未配置' }}
            </span>
            <span :style="{ color: settings.kimi_key_set ? 'var(--success)' : 'var(--text-tertiary)' }">
              <span class="status-dot" :class="settings.kimi_key_set ? '' : 'inactive'"></span>
              Kimi Key {{ settings.kimi_key_set ? '已配置' : '未配置' }}
            </span>
            <span :style="{ color: ollamaStatus.online ? 'var(--success)' : 'var(--text-tertiary)' }">
              <span class="status-dot" :class="ollamaStatus.online ? '' : 'inactive'"></span>
              Ollama {{ ollamaStatus.online ? '在线' : '离线' }}
            </span>
          </div>
          <div v-if="settings.api_provider === 'ollama'" class="field-help">
            本地部署：安装 <a href="https://ollama.com" target="_blank" rel="noopener">Ollama</a> 后执行
            <code>ollama pull {{ settings.api_model || settings.ollama_default_model || 'qwen2.5:7b' }}</code>。
            RAG 向量化可执行 <code>ollama pull nomic-embed-text</code>。
          </div>
        </div>
        <div class="form-group">
          <label class="form-label">模型名称</label>
          <input v-model="settings.api_model" class="form-input" :placeholder="modelPlaceholder" />
          <div class="field-help">API Key 只从环境变量 / backend/.env 读取，不在这里回显明文。</div>
        </div>
        <div class="form-group">
          <label class="form-label">爬虫超时（秒）</label>
          <input v-model.number="settings.scraper_timeout" type="number" class="form-input" />
        </div>
        <div class="form-group">
          <label class="form-label">出站代理（可选）</label>
          <div class="inline-row">
            <input v-model="settings.scraper_proxy_url" class="form-input" placeholder="如 http://127.0.0.1:7890 或 socks5://127.0.0.1:1080" />
            <button type="button" class="btn btn-sm" :disabled="proxyTesting || !settings.scraper_proxy_url" @click="testProxy">
              {{ proxyTesting ? '测试中...' : '测试代理' }}
            </button>
          </div>
          <div class="field-help">
            用于解决部分政府/门户站点按 IP 段屏蔽云服务器的问题（TCP 连接超时，非验证码反爬）。数据源采集会先直连，
            失败才自动改走这里配置的代理（除非该数据源单独设为「强制走代理」/「从不走代理」）。多数机场节点方向是
            境内→境外，出口若仍是境外 IP，对下面这批国内站点通常无效——请用「测试代理」按钮实测确认。
          </div>
          <div v-if="proxyTestResult" class="proxy-test-result">
            <div v-if="proxyTestResult.summary" class="muted">{{ proxyTestResult.summary }}</div>
            <div v-for="item in proxyTestResult.results" :key="item.url" class="proxy-test-row">
              <span class="status-dot" :class="item.ok ? '' : 'danger'"></span>
              <span class="proxy-test-url">{{ item.url }}</span>
              <span class="muted">{{ item.ok ? `HTTP ${item.status} · ${item.elapsed_seconds}s` : (item.error || '连接失败') }}</span>
            </div>
          </div>
        </div>
        <button type="submit" class="btn btn-primary">保存设置</button>
        <span v-if="saved" class="saved"><span class="status-dot"></span>已保存</span>
      </form>
    </div>

    <div class="card section-card">
      <div class="card-header">
        <span class="card-title">本机转发助手</span>
      </div>
      <div class="form-group">
        <div class="provider-status">
          <span :style="{ color: relayOnline ? 'var(--success)' : 'var(--text-tertiary)' }">
            <span class="status-dot" :class="relayOnline ? '' : 'inactive'"></span>
            {{ relayOnline ? `在线 ${relayStatus.connected_count} 个助手` : '离线' }}
          </span>
          <span v-if="relayStatus.token_issued" class="muted">
            令牌由 {{ relayStatus.token_issued_by || '未知' }} 于 {{ formatTime(relayStatus.token_issued_at) }} 生成
          </span>
          <span v-else class="muted">尚未生成转发令牌</span>
        </div>
        <div v-if="relayStatus.connections?.length" class="relay-conn-list">
          <div v-for="(conn, idx) in relayStatus.connections" :key="idx" class="relay-conn-row">
            <span class="status-dot"></span>
            <span>{{ conn.agent_name }}</span>
            <span class="muted">已连接 {{ Math.round(conn.connected_seconds) }}s</span>
          </div>
        </div>
        <div class="field-help">
          当服务器直连目标站点在网络层被屏蔽时，会自动尝试把抓取任务转发给这里在线的助手，
          用其真实出口 IP 完成请求（仅纯 HTTP 抓取，不涉及任何代理/翻墙服务）。安装与运行方式见
          <code>tools/relay_agent/README.md</code>。
        </div>
        <div class="inline-row" style="margin-top: 10px;">
          <button type="button" class="btn btn-sm" :disabled="relayTokenLoading" @click="createRelayToken">
            {{ relayTokenLoading ? '生成中...' : (relayStatus.token_issued ? '重置转发令牌' : '生成转发令牌') }}
          </button>
        </div>
        <div v-if="newRelayToken" class="relay-token-box">
          <div class="relay-token-warning">请立即复制到 tools/relay_agent/.env 的 RELAY_TOKEN，刷新页面后将不再显示！</div>
          <div class="inline-row">
            <input class="form-input" readonly :value="newRelayToken" @click="($event.target as HTMLInputElement).select()" />
            <button type="button" class="btn btn-sm" @click="copyRelayToken">{{ relayTokenCopied ? '已复制' : '复制' }}</button>
          </div>
        </div>
      </div>
    </div>

    <div class="card section-card">
      <div class="card-header">
        <span class="card-title">群组智能匹配规则</span>
      </div>
      <form @submit.prevent="saveMatchingRules">
        <div class="form-group">
          <label class="form-label">启用自动匹配</label>
          <div class="inline-row">
            <button type="button" class="btn btn-sm" :class="{ 'btn-primary': matching.enabled }" @click="matching.enabled = !matching.enabled">
              {{ matching.enabled ? '已启用' : '已禁用' }}
            </button>
            <span class="field-help">根据用户画像自动推荐匹配群组。</span>
          </div>
        </div>
        <div class="form-group">
          <label class="form-label">匹配维度</label>
          <div class="tag-row">
            <button v-for="tag in allTags" :key="tag" type="button"
              class="tag" :class="{ 'tag-info': matching.matchTags.includes(tag) }"
              @click="toggleTag(tag)">
              {{ tagLabels[tag] || tag }}
            </button>
          </div>
        </div>
        <button type="submit" class="btn btn-primary">保存匹配规则</button>
        <span v-if="matchSaved" class="saved"><span class="status-dot"></span>已保存</span>
      </form>
    </div>

    <div class="card section-card">
      <div class="card-header">
        <span class="card-title">技能管理 (Skills)</span>
        <div class="header-actions">
          <button class="btn btn-sm" @click="showSkillGenerator = true">AI 生成技能</button>
          <button class="btn btn-sm btn-primary" @click="openSkillDialog">+ 注册新技能</button>
        </div>
      </div>
      <table class="data-table">
        <thead>
          <tr><th>技能名称</th><th>描述</th><th>参数</th></tr>
        </thead>
        <tbody>
          <tr v-for="skill in skills" :key="skill.name">
            <td><code class="skill-name">{{ skill.name }}</code></td>
            <td class="small-text">{{ skill.description }}</td>
            <td>
              <span v-if="skill.parameters?.properties" class="muted">
                {{ Object.keys(skill.parameters.properties).join(', ') }}
              </span>
              <span v-else class="muted">无参数</span>
            </td>
          </tr>
          <tr v-if="skills.length === 0">
            <td colspan="3" class="empty-row">暂无注册技能</td>
          </tr>
        </tbody>
      </table>

      <div v-if="showSkillGenerator" class="dialog-overlay" @click.self="showSkillGenerator = false">
        <div class="card skill-dialog">
          <div class="card-header">
            <span class="card-title">AI 生成技能草稿</span>
            <button class="btn btn-text" @click="showSkillGenerator = false">关闭</button>
          </div>
          <div class="form-group">
            <label class="form-label">业务需求</label>
            <textarea v-model="skillPrompt" class="form-input" rows="5"
              placeholder="例如：生成一个技能，输入用户搜索记录和画像，返回下一步推荐内容、推荐理由和风险提示。"></textarea>
          </div>
          <div v-if="skillGenMessage" class="skill-hint">{{ skillGenMessage }}</div>
          <div class="dialog-actions">
            <button type="button" class="btn" @click="showSkillGenerator = false">取消</button>
            <button type="button" class="btn btn-primary" :disabled="skillGenerating || !skillPrompt.trim()" @click="generateSkillDraft">
              {{ skillGenerating ? '生成中...' : '生成可编辑草稿' }}
            </button>
          </div>
        </div>
      </div>

      <div v-if="showAddSkill" class="dialog-overlay" @click.self="showAddSkill = false">
        <div class="card skill-dialog large">
          <div class="card-header">
            <span class="card-title">注册新技能</span>
            <button class="btn btn-text" @click="showAddSkill = false">关闭</button>
          </div>
          <form @submit.prevent="registerSkill">
            <div class="form-group">
              <label class="form-label">技能名称</label>
              <input v-model="skillForm.name" class="form-input" required placeholder="例如：recommend_next_action" />
            </div>
            <div class="form-group">
              <label class="form-label">描述</label>
              <input v-model="skillForm.description" class="form-input" required placeholder="这个技能做什么" />
            </div>
            <div class="form-group">
              <label class="form-label">参数 JSON Schema</label>
              <textarea v-model="skillForm.parameters" class="form-input" rows="6"
                placeholder='{"type":"object","properties":{"query":{"type":"string","description":"用户输入"}},"required":["query"]}'></textarea>
            </div>
            <div class="form-group">
              <label class="form-label">处理逻辑（Python 代码）</label>
              <textarea v-model="skillForm.code" class="form-input code-area" rows="9"
                placeholder='async def handler(query: str) -> dict:&#10;    return {"result": query}'></textarea>
              <div class="field-help">定义一个 async handler 函数，接收 parameters 中定义的参数，返回 dict。</div>
            </div>
            <div class="dialog-actions">
              <button type="button" class="btn" @click="showAddSkill = false">取消</button>
              <button type="submit" class="btn btn-primary">注册</button>
            </div>
          </form>
        </div>
      </div>
    </div>

    <div class="card section-card">
      <div class="card-header">
        <span class="card-title">采集任务日志</span>
      </div>
      <table class="data-table">
        <thead>
          <tr><th>任务 ID</th><th>状态</th><th>发现/插入</th><th>错误信息</th><th>时间</th></tr>
        </thead>
        <tbody>
          <tr v-for="log in logs" :key="log.id">
            <td>{{ log.id }}</td>
            <td>
              <span class="status-dot" :class="log.status === 'success' ? '' : 'danger'"></span>
              {{ log.status }}
            </td>
            <td>{{ log.records_found }}/{{ log.records_inserted }}</td>
            <td class="error-cell">{{ log.error_message || '-' }}</td>
            <td class="small-text muted">{{ formatTime(log.started_at) }}</td>
          </tr>
          <tr v-if="logs.length === 0">
            <td colspan="5" class="empty-row">暂无采集日志</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import api from '../../api'
import { formatBeijingTime } from '../../utils/time'

const settings = ref<any>({
  system_name: '',
  api_provider: 'deepseek',
  api_model: '',
  scraper_timeout: 30,
  scraper_proxy_url: '',
  deepseek_key_set: false,
  kimi_key_set: false,
  ollama_default_model: 'qwen2.5:7b',
  ollama_embedding_model: 'nomic-embed-text',
})
const ollamaStatus = ref<any>({ online: false, models: [] })
const saved = ref(false)
const proxyTesting = ref(false)
const proxyTestResult = ref<any>(null)

const modelPlaceholder = computed(() => {
  if (settings.value.api_provider === 'ollama') return '例如：qwen2.5:7b / deepseek-r1:7b'
  if (settings.value.api_provider === 'kimi') return '例如：moonshot-v1-8k'
  return '例如：deepseek-chat'
})

function onProviderChange() {
  if (settings.value.api_provider === 'ollama' && !settings.value.api_model) {
    settings.value.api_model = settings.value.ollama_default_model || 'qwen2.5:7b'
  }
}

const allTags = ['target_city', 'target_position', 'major', 'current_stage']
const tagLabels: Record<string, string> = {
  target_city: '目标城市',
  target_position: '目标岗位',
  major: '专业',
  current_stage: '当前阶段',
}
const matching = ref({ enabled: true, matchTags: ['target_city', 'target_position', 'major'] })
const matchSaved = ref(false)

const skills = ref<any[]>([])
const logs = ref<any[]>([])
const showAddSkill = ref(false)
const showSkillGenerator = ref(false)
const skillPrompt = ref('')
const skillGenerating = ref(false)
const skillGenMessage = ref('')
const skillForm = ref({ name: '', description: '', parameters: '', code: '' })

async function fetchSettings() {
  try {
    const res: any = await api.get('/api/v1/admin/settings')
    settings.value = { ...settings.value, ...res.data }
  } catch {}
}

async function fetchOllamaStatus() {
  try {
    const res: any = await api.get('/api/v1/admin/ollama/status')
    ollamaStatus.value = res.data || { online: false, models: [] }
  } catch {
    ollamaStatus.value = { online: false, models: [] }
  }
}

async function fetchSkills() {
  try {
    const res: any = await api.get('/api/v1/admin/skills')
    skills.value = res.data || []
  } catch {}
}

async function fetchLogs() {
  try {
    const res: any = await api.get('/api/v1/admin/logs')
    logs.value = res.data || []
  } catch {}
}

async function saveSettings() {
  try {
    await api.put('/api/v1/admin/settings', { settings: settings.value })
    saved.value = true
    setTimeout(() => { saved.value = false }, 2000)
  } catch {}
}

const relayStatus = ref<any>({ connected_count: 0, connections: [], token_issued: false, token_issued_at: '', token_issued_by: '' })
const relayOnline = computed(() => (relayStatus.value.connected_count || 0) > 0)
const relayTokenLoading = ref(false)
const newRelayToken = ref('')
const relayTokenCopied = ref(false)
let relayPollTimer: ReturnType<typeof setInterval> | null = null

async function fetchRelayStatus() {
  try {
    const res: any = await api.get('/api/v1/admin/relay/status')
    relayStatus.value = res.data || relayStatus.value
  } catch {}
}

async function createRelayToken() {
  if (relayTokenLoading.value) return
  if (relayStatus.value.token_issued && !confirm('重置后旧令牌会立即失效，本机转发助手需要用新令牌重新配置，确定继续吗？')) return
  relayTokenLoading.value = true
  relayTokenCopied.value = false
  try {
    const res: any = await api.post('/api/v1/admin/relay/token')
    newRelayToken.value = res.data?.token || ''
    await fetchRelayStatus()
  } catch {} finally {
    relayTokenLoading.value = false
  }
}

async function copyRelayToken() {
  if (!newRelayToken.value) return
  try {
    await navigator.clipboard.writeText(newRelayToken.value)
    relayTokenCopied.value = true
    setTimeout(() => { relayTokenCopied.value = false }, 2000)
  } catch {}
}

async function testProxy() {
  if (!settings.value.scraper_proxy_url || proxyTesting.value) return
  proxyTesting.value = true
  proxyTestResult.value = null
  try {
    const res: any = await api.post('/api/v1/datacollection/proxy/test', {
      proxy_url: settings.value.scraper_proxy_url,
    })
    proxyTestResult.value = res.data
  } catch (err: any) {
    proxyTestResult.value = { summary: err?.response?.data?.detail || '代理测试请求失败', results: [] }
  } finally {
    proxyTesting.value = false
  }
}

function toggleTag(tag: string) {
  const idx = matching.value.matchTags.indexOf(tag)
  if (idx >= 0) matching.value.matchTags.splice(idx, 1)
  else matching.value.matchTags.push(tag)
}

async function saveMatchingRules() {
  try {
    await api.put('/api/v1/admin/matching-rules', {
      enabled: matching.value.enabled,
      match_tags: matching.value.matchTags,
    })
    matchSaved.value = true
    setTimeout(() => { matchSaved.value = false }, 2000)
  } catch {}
}

function resetSkillForm() {
  skillForm.value = { name: '', description: '', parameters: '', code: '' }
}

function openSkillDialog() {
  resetSkillForm()
  showAddSkill.value = true
}

async function generateSkillDraft() {
  if (!skillPrompt.value.trim() || skillGenerating.value) return
  skillGenerating.value = true
  skillGenMessage.value = ''
  try {
    const res: any = await api.post('/api/v1/admin/skills/draft', { prompt: skillPrompt.value })
    if (res.code && res.code !== 200) {
      skillGenMessage.value = res.message || '技能草稿生成失败'
      return
    }
    const draft = res.data || {}
    skillForm.value = {
      name: draft.name || '',
      description: draft.description || '',
      parameters: JSON.stringify(draft.parameters || {}, null, 2),
      code: draft.code || '',
    }
    skillGenMessage.value = res.message || '已生成技能草稿'
    showSkillGenerator.value = false
    showAddSkill.value = true
  } catch {
    skillGenMessage.value = '技能草稿生成失败'
  } finally {
    skillGenerating.value = false
  }
}

async function registerSkill() {
  try {
    let params = {}
    try { params = JSON.parse(skillForm.value.parameters) } catch {}
    await api.post('/api/v1/admin/skills', {
      name: skillForm.value.name,
      description: skillForm.value.description,
      parameters: params,
      code: skillForm.value.code,
    })
    showAddSkill.value = false
    resetSkillForm()
    fetchSkills()
  } catch {}
}

function formatTime(value?: string) {
  return formatBeijingTime(value)
}

onMounted(() => {
  fetchSettings()
  fetchOllamaStatus()
  fetchSkills()
  fetchLogs()
  fetchRelayStatus()
  relayPollTimer = setInterval(fetchRelayStatus, 10000)
})

onUnmounted(() => {
  if (relayPollTimer) clearInterval(relayPollTimer)
})
</script>

<style scoped>
.section-card { margin-top: 24px; }
.header-actions, .inline-row, .tag-row, .dialog-actions, .provider-status {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.provider-status {
  gap: 16px;
  margin-top: 6px;
  font-size: 12px;
}
.field-help, .muted {
  color: var(--text-tertiary);
  font-size: 12px;
}
.field-help {
  margin-top: 6px;
  line-height: 1.6;
}
.saved {
  margin-left: 12px;
  color: var(--success);
  font-size: 13px;
}
.small-text { font-size: 13px; }
.skill-name {
  font-family: var(--font-sans);
  font-size: 13px;
}
.empty-row {
  text-align: center;
  padding: 32px;
  color: var(--text-tertiary);
}
.error-cell {
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
}
.skill-dialog {
  width: min(560px, calc(100vw - 32px));
  max-height: 86vh;
  overflow-y: auto;
  margin: auto;
  position: relative;
  top: 50%;
  transform: translateY(-50%);
}
.skill-dialog.large { width: min(680px, calc(100vw - 32px)); }
.skill-hint {
  margin-bottom: 12px;
  padding: 8px 10px;
  border: 1px solid var(--border-light);
  background: var(--bg-secondary);
  color: var(--text-secondary);
  font-size: 12px;
}
.code-area {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
}
.proxy-test-result {
  margin-top: 10px;
  padding: 8px 10px;
  border: 1px solid var(--border-light);
  background: var(--bg-secondary);
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.proxy-test-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
}
.proxy-test-url {
  min-width: 180px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
.relay-conn-list {
  margin-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.relay-conn-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
}
.relay-token-box {
  margin-top: 10px;
  padding: 10px;
  border: 1px solid var(--danger, #e5484d);
  background: var(--bg-secondary);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.relay-token-warning {
  color: var(--danger, #e5484d);
  font-size: 12px;
  font-weight: 600;
}
</style>
