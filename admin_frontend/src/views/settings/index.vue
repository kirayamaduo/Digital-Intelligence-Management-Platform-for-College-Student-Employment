<template>
  <div class="settings-page">
    <!-- 系统设置 -->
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
          <label class="form-label">默认AI模型（保存后立即生效）</label>
          <select v-model="settings.api_provider" class="form-input" @change="onProviderChange">
            <option value="deepseek">DeepSeek（云端）</option>
            <option value="kimi">Kimi / Moonshot（云端）</option>
            <option value="ollama">Ollama（本地大模型）</option>
          </select>
          <div style="font-size:12px;margin-top:6px;display:flex;gap:16px;flex-wrap:wrap;">
            <span :style="{ color: settings.deepseek_key_set ? 'var(--success)' : 'var(--text-tertiary)' }">
              <span class="status-dot" :class="settings.deepseek_key_set ? '' : 'inactive'"></span>DeepSeek Key {{ settings.deepseek_key_set ? '已配置' : '未配置' }}
            </span>
            <span :style="{ color: settings.kimi_key_set ? 'var(--success)' : 'var(--text-tertiary)' }">
              <span class="status-dot" :class="settings.kimi_key_set ? '' : 'inactive'"></span>Kimi Key {{ settings.kimi_key_set ? '已配置' : '未配置' }}
            </span>
            <span :style="{ color: ollamaStatus.online ? 'var(--success)' : 'var(--text-tertiary)' }">
              <span class="status-dot" :class="ollamaStatus.online ? '' : 'inactive'"></span>
              Ollama {{ ollamaStatus.online ? '在线' : '离线' }}
            </span>
          </div>
          <div v-if="settings.api_provider === 'ollama'" style="font-size:12px;color:var(--text-tertiary);margin-top:8px;line-height:1.6;">
            本地部署：安装 <a href="https://ollama.com" target="_blank" rel="noopener">Ollama</a> 后执行
            <code>ollama pull {{ settings.api_model || settings.ollama_default_model || 'qwen2.5:7b' }}</code>。
            RAG 向量化可执行 <code>ollama pull nomic-embed-text</code>（在 backend/.env 配置 OLLAMA_EMBEDDING_MODEL）。
          </div>
        </div>
        <div class="form-group">
          <label class="form-label">模型名称（留空=用所选 provider 默认模型）</label>
          <input v-model="settings.api_model" class="form-input" :placeholder="modelPlaceholder" />
          <div style="font-size:12px;color:var(--text-tertiary);margin-top:6px;">
            API Key 仅从环境变量 / backend/.env 读取，不在此填写（运行 setup_api_key 脚本配置）。
          </div>
        </div>
        <div class="form-group">
          <label class="form-label">爬虫超时（秒）</label>
          <input v-model.number="settings.scraper_timeout" type="number" class="form-input" />
        </div>
        <button type="submit" class="btn btn-primary">保存设置</button>
        <span v-if="saved" style="margin-left:12px;color:var(--success);font-size:13px;"><span class="status-dot"></span>已保存</span>
      </form>
    </div>

    <!-- 群组匹配规则 -->
    <div class="card" style="margin-top:24px;">
      <div class="card-header">
        <span class="card-title">群组智能匹配规则</span>
      </div>
      <form @submit.prevent="saveMatchingRules">
        <div class="form-group">
          <label class="form-label">启用自动匹配</label>
          <div style="display:flex;align-items:center;gap:12px;">
            <button type="button" class="btn btn-sm" :class="{'btn-primary': matching.enabled}" @click="matching.enabled = !matching.enabled">
              {{ matching.enabled ? '已启用' : '已禁用' }}
            </button>
            <span style="font-size:13px;color:var(--text-tertiary);">
              根据用户画像自动推荐匹配群组
            </span>
          </div>
        </div>
        <div class="form-group">
          <label class="form-label">匹配维度（多选）</label>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button v-for="tag in allTags" :key="tag" type="button"
              class="tag" :class="{'tag-info': matching.matchTags.includes(tag)}"
              :style="{cursor:'pointer'}"
              @click="toggleTag(tag)">
              {{ tagLabels[tag] || tag }}
            </button>
          </div>
        </div>
        <button type="submit" class="btn btn-primary">保存匹配规则</button>
        <span v-if="matchSaved" style="margin-left:12px;color:var(--success);font-size:13px;"><span class="status-dot"></span>已保存</span>
      </form>
    </div>

    <!-- 技能管理 -->
    <div class="card" style="margin-top:24px;">
      <div class="card-header">
        <span class="card-title">技能管理 (Skills)</span>
        <button class="btn btn-sm btn-primary" @click="showAddSkill = true">+ 注册新技能</button>
      </div>
      <table class="data-table">
        <thead>
          <tr><th>技能名称</th><th>描述</th><th>参数</th></tr>
        </thead>
        <tbody>
          <tr v-for="skill in skills" :key="skill.name">
            <td><code style="font-family:var(--font-sans);font-size:13px;">{{ skill.name }}</code></td>
            <td style="font-size:13px;">{{ skill.description }}</td>
            <td>
              <span v-if="skill.parameters?.properties" style="font-size:12px;color:var(--text-tertiary);font-family:var(--font-sans);">
                {{ Object.keys(skill.parameters.properties).join(', ') }}
              </span>
              <span v-else style="font-size:12px;color:var(--text-tertiary);">无参数</span>
            </td>
          </tr>
          <tr v-if="skills.length === 0">
            <td colspan="3" style="text-align:center;padding:32px;color:var(--text-tertiary);">暂无注册技能</td>
          </tr>
        </tbody>
      </table>

      <!-- 注册新技能对话框 -->
      <div v-if="showAddSkill" class="dialog-overlay" @click.self="showAddSkill = false">
        <div class="card" style="width:520px;margin:auto;position:relative;top:50%;transform:translateY(-50%);">
          <div class="card-header">
            <span class="card-title">注册新技能</span>
            <button class="btn btn-text" @click="showAddSkill = false">关闭</button>
          </div>
          <form @submit.prevent="registerSkill">
            <div class="form-group">
              <label class="form-label">技能名称</label>
              <input v-model="skillForm.name" class="form-input" required placeholder="如：my_custom_skill" />
            </div>
            <div class="form-group">
              <label class="form-label">描述</label>
              <input v-model="skillForm.description" class="form-input" required placeholder="技能作何用途" />
            </div>
            <div class="form-group">
              <label class="form-label">参数 JSON Schema</label>
              <textarea v-model="skillForm.parameters" class="form-input" rows="6"
                placeholder='{"type":"object","properties":{"param1":{"type":"string","description":"参数说明"}},"required":["param1"]}'></textarea>
            </div>
            <div class="form-group">
              <label class="form-label">处理逻辑（Python代码）</label>
              <textarea v-model="skillForm.code" class="form-input" rows="8"
                placeholder='async def handler(param1: str) -> dict:&#10;    """实现技能的调用逻辑"""&#10;    return {"result": f"hello {param1}"}'></textarea>
              <div style="font-size:12px;color:var(--text-tertiary);margin-top:4px;">
                定义一个 async handler 函数，接收 parameters 中定义的参数，返回 dict
              </div>
            </div>
            <div style="display:flex;gap:12px;justify-content:flex-end;">
              <button type="button" class="btn" @click="showAddSkill = false">取消</button>
              <button type="submit" class="btn btn-primary">注册</button>
            </div>
          </form>
        </div>
      </div>
    </div>

    <!-- 系统日志 -->
    <div class="card" style="margin-top:24px;">
      <div class="card-header">
        <span class="card-title">采集任务日志</span>
      </div>
      <table class="data-table">
        <thead>
          <tr><th>任务ID</th><th>状态</th><th>发现/插入</th><th>错误信息</th><th>时间</th></tr>
        </thead>
        <tbody>
          <tr v-for="log in logs" :key="log.id">
            <td>{{ log.id }}</td>
            <td>
              <span class="status-dot" :class="log.status === 'success' ? '' : 'danger'"></span>
              {{ log.status }}
            </td>
            <td>{{ log.records_found }}/{{ log.records_inserted }}</td>
            <td style="max-width:200px;overflow:hidden;text-overflow:ellipsis;font-size:13px;">{{ log.error_message || '-' }}</td>
            <td style="font-size:13px;color:var(--text-tertiary);">{{ log.started_at?.slice(0,16) || '-' }}</td>
          </tr>
          <tr v-if="logs.length === 0">
            <td colspan="5" style="text-align:center;padding:32px;color:var(--text-tertiary);">暂无采集日志</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import api from '../../api'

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
  if (settings.value.api_provider === 'ollama') return '如 qwen2.5:7b / deepseek-r1:7b'
  if (settings.value.api_provider === 'kimi') return '如 moonshot-v1-8k'
  return '如 deepseek-chat'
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
  try { const res: any = await api.get('/api/v1/admin/skills'); skills.value = res.data || [] } catch {}
}

async function fetchLogs() {
  try { const res: any = await api.get('/api/v1/admin/logs'); logs.value = res.data || [] } catch {}
}

async function saveSettings() {
  try {
    await api.put('/api/v1/admin/settings', { settings: settings.value })
    saved.value = true
    setTimeout(() => saved.value = false, 2000)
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
    setTimeout(() => matchSaved.value = false, 2000)
  } catch {}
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
    skillForm.value = { name: '', description: '', parameters: '', code: '' }
    fetchSkills()
  } catch {}
}

onMounted(() => {
  fetchSettings()
  fetchOllamaStatus()
  fetchSkills()
  fetchLogs()
})
</script>
