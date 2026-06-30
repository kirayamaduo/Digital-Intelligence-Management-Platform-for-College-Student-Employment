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
        <button type="submit" class="btn btn-primary">保存设置</button>
        <span v-if="saved" class="saved"><span class="status-dot"></span>已保存</span>
      </form>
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
import { ref, computed, onMounted } from 'vue'
import api from '../../api'
import { formatBeijingTime } from '../../utils/time'

const settings = ref<any>({
  system_name: '',
  api_provider: 'deepseek',
  api_model: '',
  scraper_timeout: 30,
  deepseek_key_set: false,
  kimi_key_set: false,
  ollama_default_model: 'qwen2.5:7b',
  ollama_embedding_model: 'nomic-embed-text',
})
const ollamaStatus = ref<any>({ online: false, models: [] })
const saved = ref(false)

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
</style>
