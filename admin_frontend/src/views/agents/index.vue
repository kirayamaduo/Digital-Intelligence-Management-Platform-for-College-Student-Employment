<template>
  <div class="agents-page">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:24px;">
      <p style="color:var(--text-tertiary);font-size:14px;">配置和管理AI数字员工。创建员工适合手动配置；数字员工生成会根据业务需求先生成一份可编辑草稿。</p>
      <div style="display:flex;gap:10px;">
        <button class="btn" @click="showGeneratorDialog = true">数字员工生成</button>
        <button class="btn btn-primary" @click="openCreateDialog">+ 创建员工</button>
      </div>
    </div>

    <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:20px;">
      <div v-for="agent in agents" :key="agent.id" class="card agent-card">
        <div class="card-header" style="padding-bottom:12px;margin-bottom:12px;">
          <div>
            <span class="card-title">{{ agent.name }}</span>
            <span class="tag" style="margin-left:8px;">{{ roleLabel(agent.role_type) }}</span>
          </div>
          <span class="status-dot" :class="agent.status === 'active' ? '' : 'inactive'"></span>
        </div>
        
        <div style="font-size:13px;color:var(--text-secondary);line-height:2;margin-bottom:12px;font-family:var(--font-sans);">
          <div>模型：{{ agent.model }}</div>
          <div>技能：{{ (agent.skills || []).join('、') || '无' }}</div>
        </div>
        
        <div class="divider"></div>
        
        <div v-if="expandedAgent === agent.id" style="margin-bottom:12px;">
          <div style="font-size:12px;color:var(--text-tertiary);margin-bottom:4px;font-family:var(--font-sans);">系统提示词：</div>
          <div style="font-size:13px;color:var(--text-secondary);line-height:1.8;padding:12px;background:var(--bg-secondary);font-family:var(--font-sans);">
            {{ agent.system_prompt || '（未设置）' }}
          </div>
        </div>
        
        <div style="display:flex;gap:8px;">
          <button class="btn btn-sm" @click="expandedAgent = expandedAgent === agent.id ? null : agent.id">
            {{ expandedAgent === agent.id ? '收起' : '详情' }}
          </button>
          <button class="btn btn-sm btn-primary" @click="talkToAgent(agent)">对话</button>
          <button class="btn btn-text btn-sm" @click="editAgent(agent)">编辑</button>
          <button class="btn btn-text btn-sm" style="color:var(--danger);" @click="deleteAgent(agent)">删除</button>
        </div>
        
        <!-- 对话区域 -->
        <div v-if="talkingAgent === agent.id" style="margin-top:16px;border-top:1px solid var(--border-light);padding-top:16px;">
          <div style="max-height:200px;overflow-y:auto;margin-bottom:12px;font-size:14px;line-height:1.8;font-family:var(--font-sans);">
            <div v-for="(msg, i) in agentConversations[agent.id] || []" :key="i" 
              :style="{textAlign: msg.role === 'user' ? 'right' : 'left', marginBottom: '8px', color: msg.role === 'user' ? 'var(--text-primary)' : 'var(--text-secondary)'}">
              <span style="display:inline-block;padding:8px 16px;background:var(--bg-secondary);max-width:80%;">
                {{ msg.content }}
              </span>
            </div>
          </div>
          <div style="display:flex;gap:8px;">
            <input v-model="chatInputs[agent.id]" class="form-input" placeholder="输入消息..." @keyup.enter="sendMessage(agent)" />
            <button class="btn btn-sm" @click="sendMessage(agent)" :disabled="!chatInputs[agent.id]?.trim()">发送</button>
          </div>
        </div>
      </div>
    </div>

    <!-- 数字员工生成 -->
    <div v-if="showGeneratorDialog" class="dialog-overlay" @click.self="showGeneratorDialog = false">
      <div class="card dialog-card">
        <div class="card-header">
          <span class="card-title">数字员工生成</span>
          <button class="btn btn-text" @click="showGeneratorDialog = false">关闭</button>
        </div>
        <p class="dialog-help">
          用自然语言描述职责、数据来源、可调用技能和输出边界。系统会生成名称、分类、技能和系统提示词，生成后仍需管理员确认保存。
        </p>
        <div class="form-group">
          <label class="form-label">业务需求</label>
          <textarea
            v-model="generatorPrompt"
            class="form-input"
            rows="6"
            placeholder="描述这个数字员工要服务的用户、要调用的知识/技能、输出格式和边界..."
          ></textarea>
        </div>
        <div v-if="generatorMessage" style="font-size:13px;color:var(--text-secondary);margin-bottom:12px;">
          {{ generatorMessage }}
        </div>
        <div style="display:flex;gap:12px;justify-content:flex-end;">
          <button type="button" class="btn" @click="showGeneratorDialog = false">取消</button>
          <button type="button" class="btn btn-primary" :disabled="generating || !generatorPrompt.trim()" @click="generateAgentDraft">
            {{ generating ? '生成中...' : '生成员工草稿' }}
          </button>
        </div>
      </div>
    </div>

    <!-- 创建对话框 -->
    <div v-if="showAddDialog" class="dialog-overlay" @click.self="closeAgentDialog">
      <div class="card dialog-card compact">
        <div class="card-header">
          <span class="card-title">{{ editingAgentId ? '编辑数字员工' : '创建数字员工' }}</span>
          <button class="btn btn-text" @click="closeAgentDialog">关闭</button>
        </div>
        <p class="dialog-help">
          {{ editingAgentId ? '修改员工名称、分类、模型、技能和系统提示词后保存。' : '这里是手动创建入口：填写员工名称、分类、模型、技能和系统提示词即可上线一个可对话的数字员工。' }}
        </p>
        <form @submit.prevent="submitAgent">
          <div class="form-group">
            <label class="form-label">名称</label>
            <input v-model="form.name" class="form-input" required placeholder="如：政策解读专员" />
          </div>
          <div class="form-group">
            <label class="form-label">角色类型</label>
            <select v-model="form.role_type" class="form-input">
              <option v-for="item in roleTypeOptions" :key="item.value" :value="item.value">{{ item.label }}</option>
              <option value="__custom__">自定义分类</option>
            </select>
            <input
              v-if="form.role_type === '__custom__'"
              v-model="form.customRoleType"
              class="form-input role-custom-input"
              placeholder="输入自定义分类，如 scholarship_advisor"
            />
            <div style="font-size:12px;color:var(--text-tertiary);margin-top:4px;">
              当前显示名：{{ currentRoleDisplay }}
            </div>
          </div>
          <div class="form-group">
            <label class="form-label">模型</label>
            <select v-model="form.model" class="form-input">
              <option value="deepseek-chat">DeepSeek Chat</option>
              <option value="moonshot-v1-8k">Kimi</option>
            </select>
          </div>
          <div class="form-group">
            <label class="form-label">可用技能</label>
            <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:4px;">
              <button v-for="skill in availableSkills" :key="skill.name" type="button"
                class="tag" :class="{ 'tag-info': form.selectedSkills.includes(skill.name) }"
                :style="{cursor:'pointer', padding:'6px 12px', fontSize:'13px'}"
                @click="toggleSkill(skill.name)">
                {{ skill.name }}
              </button>
              <div v-if="!availableSkills.length" style="font-size:13px;color:var(--text-tertiary);padding:4px 0;">
                暂无可用技能，请先在"系统设置"中注册
              </div>
            </div>
            <div style="font-size:12px;color:var(--text-tertiary);margin-top:4px;">
              已选：{{ form.selectedSkills.join('、') || '无' }}
            </div>
          </div>
          <div class="form-group">
            <label class="form-label">系统提示词</label>
            <textarea v-model="form.system_prompt" class="form-input" placeholder="设定AI角色的行为和知识边界..." rows="4"></textarea>
          </div>
          <div style="display:flex;gap:12px;justify-content:flex-end;">
            <button type="button" class="btn" @click="closeAgentDialog">取消</button>
            <button type="submit" class="btn btn-primary">{{ editingAgentId ? '保存' : '创建' }}</button>
          </div>
        </form>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import api from '../../api'
import type { Agent } from '../../types'

const agents = ref<Agent[]>([])
const expandedAgent = ref<number | null>(null)
const showAddDialog = ref(false)
const showGeneratorDialog = ref(false)
const generating = ref(false)
const generatorPrompt = ref('')
const generatorMessage = ref('')
const editingAgentId = ref<number | null>(null)
const talkingAgent = ref<number | null>(null)
const agentConversations = ref<Record<number, {role:string;content:string}[]>>({})
const chatInputs = ref<Record<number, string>>({})

const form = reactive({
  name: '',
  role_type: 'policy_analyst',
  customRoleType: '',
  model: 'deepseek-chat',
  selectedSkills: [] as string[],
  system_prompt: '',
  status: 'active',
})

const roleLabels: Record<string, string> = {
  policy_analyst: '政策解读',
  data_analyst: '数据分析',
  safety_auditor: '安全审核',
  persona_analyst: '画像分析',
  knowledge_rag_specialist: '知识库检索',
  workflow_policy_job_recommender: '集成工作流',
}

const roleTypeOptions = Object.entries(roleLabels).map(([value, label]) => ({ value, label }))
const availableSkills = ref<any[]>([])

function roleLabel(roleType: string) {
  if (!roleType) return '未分类'
  return roleLabels[roleType] || `自定义：${roleType.replace(/_/g, ' ')}`
}

function normalizeRoleType(value: string) {
  return (value || '')
    .trim()
    .replace(/\s+/g, '_')
    .slice(0, 50) || 'custom_agent'
}

function selectedRoleType() {
  return form.role_type === '__custom__'
    ? normalizeRoleType(form.customRoleType)
    : form.role_type
}

const currentRoleDisplay = computed(() => roleLabel(selectedRoleType()))

function resetForm() {
  form.name = ''
  form.role_type = 'policy_analyst'
  form.customRoleType = ''
  form.model = 'deepseek-chat'
  form.selectedSkills = []
  form.system_prompt = ''
  form.status = 'active'
  editingAgentId.value = null
}

function openCreateDialog() {
  resetForm()
  showAddDialog.value = true
}

function closeAgentDialog() {
  showAddDialog.value = false
  resetForm()
}

async function fetchSkills() {
  try { const res: any = await api.get('/api/v1/admin/skills'); availableSkills.value = res.data || [] } catch {}
}

function toggleSkill(name: string) {
  const idx = form.selectedSkills.indexOf(name)
  if (idx >= 0) form.selectedSkills.splice(idx, 1)
  else form.selectedSkills.push(name)
}

async function fetchAgents() {
  try { const res: any = await api.get('/api/v1/agents'); agents.value = res.data || [] } catch {}
}

async function submitAgent() {
  const payload: any = {
    name: form.name,
    role_type: selectedRoleType(),
    model: form.model,
    skills: form.selectedSkills,
    system_prompt: form.system_prompt,
  }
  try {
    if (editingAgentId.value) {
      payload.status = form.status
      await api.put(`/api/v1/agents/${editingAgentId.value}`, payload)
    } else {
      await api.post('/api/v1/agents', payload)
    }
    closeAgentDialog()
    resetForm()
    fetchAgents()
  } catch {}
}

async function generateAgentDraft() {
  if (!generatorPrompt.value.trim()) return
  generating.value = true
  generatorMessage.value = ''
  try {
    const res: any = await api.post('/api/v1/agents/draft', {
      prompt: generatorPrompt.value,
      skills: form.selectedSkills,
    })
    if (res.code && res.code !== 200) {
      generatorMessage.value = res.message || '数字员工生成失败'
      return
    }
    const draft = res.data || {}
    form.name = draft.name || ''
    const draftRole = draft.role_type || 'policy_analyst'
    if (roleLabels[draftRole]) {
      form.role_type = draftRole
      form.customRoleType = ''
    } else {
      form.role_type = '__custom__'
      form.customRoleType = draftRole
    }
    form.model = draft.model || 'deepseek-chat'
    form.selectedSkills = Array.isArray(draft.skills) ? draft.skills : []
    form.system_prompt = draft.system_prompt || ''
    form.status = 'active'
    editingAgentId.value = null
    generatorMessage.value = res.message || '已生成数字员工草稿'
    showGeneratorDialog.value = false
    showAddDialog.value = true
  } catch {
    generatorMessage.value = '数字员工生成失败'
  } finally {
    generating.value = false
  }
}

async function deleteAgent(agent: Agent) {
  const ok = window.confirm(`确认删除数字员工「${agent.name}」吗？删除后不可恢复。`)
  if (!ok) return
  try { await api.delete(`/api/v1/agents/${agent.id}`); fetchAgents() } catch {}
}

function talkToAgent(agent: Agent) {
  if (talkingAgent.value === agent.id) {
    talkingAgent.value = null
  } else {
    talkingAgent.value = agent.id
    if (!agentConversations.value[agent.id]) {
      agentConversations.value[agent.id] = [{ role: 'assistant', content: `你好！我是${agent.name}，有什么可以帮你的吗？` }]
    }
  }
}

async function sendMessage(agent: Agent) {
  const input = chatInputs.value[agent.id]
  if (!input?.trim()) return
  
  if (!agentConversations.value[agent.id]) agentConversations.value[agent.id] = []
  agentConversations.value[agent.id].push({ role: 'user', content: input })
  chatInputs.value[agent.id] = ''
  
  try {
    const res: any = await api.post(`/api/v1/agents/${agent.id}/talk`, { message: input })
    agentConversations.value[agent.id].push({ role: 'assistant', content: res.data?.reply || '抱歉，我暂时无法回答这个问题。' })
  } catch {
    agentConversations.value[agent.id].push({ role: 'assistant', content: '（连接失败，请稍后重试）' })
  }
}

function editAgent(agent: Agent) {
  editingAgentId.value = agent.id
  form.name = agent.name
  if (roleLabels[agent.role_type]) {
    form.role_type = agent.role_type
    form.customRoleType = ''
  } else {
    form.role_type = '__custom__'
    form.customRoleType = agent.role_type
  }
  form.model = agent.model
  form.selectedSkills = (agent.skills || []).slice()
  form.system_prompt = agent.system_prompt || ''
  form.status = agent.status || 'active'
  showAddDialog.value = true
}

onMounted(() => { fetchAgents(); fetchSkills() })
</script>

<style scoped>
.dialog-overlay {
  position: fixed;
  inset: 0;
  z-index: 300;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: rgba(18, 24, 32, .38);
}

.dialog-card {
  width: min(560px, calc(100vw - 48px));
  max-height: calc(100vh - 48px);
  overflow-y: auto;
}

.dialog-card.compact {
  width: min(520px, calc(100vw - 48px));
}

.dialog-help {
  margin: 0 0 16px;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.7;
}

.role-custom-input {
  margin-top: 8px;
}
</style>
