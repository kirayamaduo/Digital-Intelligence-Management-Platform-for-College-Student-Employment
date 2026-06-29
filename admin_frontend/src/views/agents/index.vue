<template>
  <div class="agents-page">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:24px;">
      <p style="color:var(--text-tertiary);font-size:14px;">配置和管理AI数字员工，每个员工可挂载不同技能</p>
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
            <span class="tag" style="margin-left:8px;">{{ roleLabels[agent.role_type] || agent.role_type }}</span>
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
          <button class="btn btn-text btn-sm" style="color:var(--danger);" @click="deleteAgent(agent.id)">删除</button>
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
      <div class="card" style="width:560px;margin:auto;position:relative;top:50%;transform:translateY(-50%);">
        <div class="card-header">
          <span class="card-title">数字员工生成</span>
          <button class="btn btn-text" @click="showGeneratorDialog = false">关闭</button>
        </div>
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
    <div v-if="showAddDialog" class="dialog-overlay" @click.self="showAddDialog = false">
      <div class="card" style="width:520px;margin:auto;position:relative;top:50%;transform:translateY(-50%);">
        <div class="card-header">
          <span class="card-title">创建数字员工</span>
          <button class="btn btn-text" @click="showAddDialog = false">关闭</button>
        </div>
        <form @submit.prevent="createAgent">
          <div class="form-group">
            <label class="form-label">名称</label>
            <input v-model="form.name" class="form-input" required placeholder="如：政策解读专员" />
          </div>
          <div class="form-group">
            <label class="form-label">角色类型</label>
            <select v-model="form.role_type" class="form-input">
              <option v-if="!knownRoleTypes.includes(form.role_type)" :value="form.role_type">{{ form.role_type }}</option>
              <option value="policy_analyst">政策解读专员</option>
              <option value="data_analyst">就业数据分析员</option>
              <option value="safety_auditor">安全审核员</option>
              <option value="persona_analyst">画像分析员</option>
              <option value="knowledge_rag_specialist">知识库检索员</option>
              <option value="workflow_policy_job_recommender">政策岗位匹配员</option>
            </select>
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
            <button type="button" class="btn" @click="showAddDialog = false">取消</button>
            <button type="submit" class="btn btn-primary">创建</button>
          </div>
        </form>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import api from '../../api'
import type { Agent } from '../../types'

const agents = ref<Agent[]>([])
const expandedAgent = ref<number | null>(null)
const showAddDialog = ref(false)
const showGeneratorDialog = ref(false)
const generating = ref(false)
const generatorPrompt = ref('')
const generatorMessage = ref('')
const talkingAgent = ref<number | null>(null)
const agentConversations = ref<Record<number, {role:string;content:string}[]>>({})
const chatInputs = ref<Record<number, string>>({})

const form = reactive({
  name: '',
  role_type: 'policy_analyst',
  model: 'deepseek-chat',
  selectedSkills: [] as string[],
  system_prompt: '',
})

const knownRoleTypes = [
  'policy_analyst',
  'data_analyst',
  'safety_auditor',
  'persona_analyst',
  'knowledge_rag_specialist',
  'workflow_policy_job_recommender',
]

const roleLabels: Record<string, string> = {
  policy_analyst: '政策解读',
  data_analyst: '数据分析',
  safety_auditor: '安全审核',
  persona_analyst: '画像分析',
  knowledge_rag_specialist: '知识库检索',
  workflow_policy_job_recommender: '集成工作流',
}

const availableSkills = ref<any[]>([])

function resetForm() {
  form.name = ''
  form.role_type = 'policy_analyst'
  form.model = 'deepseek-chat'
  form.selectedSkills = []
  form.system_prompt = ''
}

function openCreateDialog() {
  resetForm()
  showAddDialog.value = true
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

async function createAgent() {
  try {
    await api.post('/api/v1/agents', {
      name: form.name,
      role_type: form.role_type,
      model: form.model,
      skills: form.selectedSkills,
      system_prompt: form.system_prompt,
    })
    showAddDialog.value = false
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
    form.role_type = draft.role_type || 'policy_analyst'
    form.model = draft.model || 'deepseek-chat'
    form.selectedSkills = Array.isArray(draft.skills) ? draft.skills : []
    form.system_prompt = draft.system_prompt || ''
    generatorMessage.value = res.message || '已生成数字员工草稿'
    showGeneratorDialog.value = false
    showAddDialog.value = true
  } catch {
    generatorMessage.value = '数字员工生成失败'
  } finally {
    generating.value = false
  }
}

async function deleteAgent(id: number) {
  try { await api.delete(`/api/v1/agents/${id}`); fetchAgents() } catch {}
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
  form.name = agent.name
  form.role_type = agent.role_type
  form.model = agent.model
  form.selectedSkills = (agent.skills || []).slice()
  form.system_prompt = agent.system_prompt || ''
  showAddDialog.value = true
}

onMounted(() => { fetchAgents(); fetchSkills() })
</script>
