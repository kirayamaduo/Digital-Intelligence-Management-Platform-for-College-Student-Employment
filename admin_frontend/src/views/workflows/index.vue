<template>
  <div class="workflows-page">
    <div class="toolbar">
      <div>
        <p>面向大量工作流的库视图。普通创建用于手动定义节点；工作流生成会先产出可编辑草稿，启用后由内置执行器按安全节点自动运行。</p>
      </div>
      <div class="toolbar-actions">
        <button class="btn" @click="refreshAll">刷新</button>
        <button class="btn" @click="openAiBuilder">工作流生成</button>
        <button class="btn btn-primary" @click="openCreate">创建工作流</button>
      </div>
    </div>

    <div class="status-strip">
      <div><span>画像待处理</span><strong>{{ persona.pending_events ?? 0 }}</strong></div>
      <div><span>知识切片</span><strong>{{ knowledge.total_chunks ?? 0 }}</strong></div>
      <div><span>知识向量</span><strong>{{ knowledge.total_vectors ?? 0 }}</strong></div>
      <div><span>通用向量</span><strong>{{ vectorDb.total_records ?? 0 }}</strong></div>
    </div>

    <div class="library-toolbar">
      <input v-model="keyword" class="form-input" placeholder="搜索工作流名称、描述、code" />
      <select v-model="typeFilter" class="form-input">
        <option value="">全部类型</option>
        <option v-for="item in workflowTypeOptions" :key="item.value" :value="item.value">{{ item.label }}</option>
      </select>
      <select v-model="statusFilter" class="form-input">
        <option value="">全部状态</option>
        <option value="active">启用</option>
        <option value="draft">草稿</option>
        <option value="disabled">停用</option>
      </select>
    </div>

    <div v-if="message" class="notice">{{ message }}</div>

    <div class="workflow-grid">
      <button
        v-for="item in filteredWorkflows"
        :key="item.id"
        class="card workflow-card"
        @click="openDetail(item)"
      >
        <div class="workflow-top">
          <span class="type-pill">{{ typeText(item.workflow_type) }}</span>
          <span class="workflow-badges">
            <span v-if="isProtected(item)" class="type-pill protected">受保护</span>
            <span class="status-pill" :class="item.status">{{ statusText(item.status) }}</span>
          </span>
        </div>
        <strong class="workflow-name">{{ item.name }}</strong>
        <span class="workflow-code">{{ item.code }}</span>
        <p>{{ briefDescription(item.description) }}</p>
        <div class="workflow-meta">
          <span>{{ item.trigger_modes?.length || 0 }} 个入口</span>
          <span>{{ item.source || '-' }} · {{ item.version || '-' }}</span>
        </div>
        <div class="mermaid-preview" v-html="diagramHtml[item.code] || '<span>图例加载中</span>'"></div>
      </button>
    </div>

    <div v-if="!filteredWorkflows.length" class="empty-state card">没有匹配的工作流</div>

    <div class="split-grid">
      <div class="card">
        <div class="card-header">
          <span class="card-title">最近运行记录</span>
          <span class="muted">workflow_runs</span>
        </div>
        <div class="runs-table-wrap">
          <table class="data-table">
            <thead>
              <tr><th>ID</th><th>触发</th><th>操作者</th><th>状态</th><th>摘要</th><th>时间</th></tr>
            </thead>
            <tbody>
              <tr v-for="run in runs" :key="run.id">
                <td>{{ run.id }}</td>
                <td>{{ triggerText(run.trigger_mode) }}</td>
                <td>{{ run.user_id ? `账号 #${run.user_id}` : '系统' }}</td>
                <td>
                  {{ run.status }}
                  <span v-if="run.admin_summary?.skipped_steps" class="run-partial-tag" title="部分节点尚未接入真实执行逻辑">部分演示</span>
                </td>
                <td>{{ runSummary(run) }}</td>
                <td>{{ formatDate(run.created_at) }}</td>
              </tr>
              <tr v-if="!runs.length"><td colspan="6" class="empty-cell">暂无运行记录</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <span class="card-title">知识库与画像闭环</span>
          <span class="muted">管理员观测</span>
        </div>
        <div class="health-lines">
          <div><span>知识库覆盖率</span><strong>{{ knowledge.coverage_percent ?? 0 }}%</strong></div>
          <div><span>知识库健康</span><strong>{{ knowledge.health || '-' }}</strong></div>
          <div><span>向量库健康</span><strong>{{ vectorDb.health || '-' }}</strong></div>
          <div><span>画像 worker</span><strong>{{ workers.persona_loop || '-' }}</strong></div>
        </div>
      </div>
    </div>

    <div v-if="drawerOpen" class="modal-mask" @click.self="closeDrawer">
      <section class="workflow-modal">
        <header class="modal-head">
          <div>
            <span class="type-pill">{{ modalMode === 'create' ? '新工作流' : typeText(activeWorkflow?.workflow_type) }}</span>
            <span v-if="activeWorkflow && isProtected(activeWorkflow)" class="type-pill protected">系统保护</span>
            <h3>{{ modalTitle }}</h3>
            <p>{{ modalSubtitle }}</p>
          </div>
          <button class="icon-button" @click="closeDrawer" aria-label="关闭">×</button>
        </header>

        <div v-if="modalMode === 'detail' && activeWorkflow" class="modal-body">
          <div class="modal-actions">
            <button class="btn btn-primary" :disabled="isProtected(activeWorkflow)" @click="startEdit(activeWorkflow)">
              {{ isProtected(activeWorkflow) ? '系统工作流不可直接编辑' : '编辑' }}
            </button>
            <button
              class="btn"
              :disabled="!canRun(activeWorkflow)"
              :title="runDisabledHint(activeWorkflow)"
              @click="runWorkflow"
            >试运行</button>
            <button class="btn" @click="duplicateWorkflow(activeWorkflow)">复制为新版本</button>
            <button
              v-if="needsWorkflowAgent(activeWorkflow)"
              class="btn"
              :disabled="bindingAgent"
              @click="bindWorkflowAgent(activeWorkflow)"
            >
              {{ bindingAgent ? '补齐中...' : '补齐数字员工入口' }}
            </button>
            <button
              v-if="!isProtected(activeWorkflow)"
              class="btn btn-danger"
              :disabled="deleting"
              @click="deleteWorkflow(activeWorkflow)"
            >
              {{ deleting ? '删除中...' : '删除' }}
            </button>
          </div>
          <div class="detail-grid">
            <div>
              <div class="mermaid-full" v-html="diagramHtml[activeWorkflow.code] || ''"></div>
              <details class="mermaid-box">
                <summary>Mermaid 源码</summary>
                <pre>{{ activeWorkflow.mermaid }}</pre>
              </details>
            </div>
            <div>
              <div class="info-list">
                <div><span>Code</span><strong>{{ activeWorkflow.code }}</strong></div>
                <div><span>状态</span><strong>{{ statusText(activeWorkflow.status) }}</strong></div>
                <div><span>来源</span><strong>{{ activeWorkflow.source }}</strong></div>
                <div><span>版本</span><strong>{{ activeWorkflow.version }}</strong></div>
                <div><span>保护</span><strong>{{ isProtected(activeWorkflow) ? '系统保护' : '可编辑' }}</strong></div>
              </div>
              <div class="trigger-row">
                <span v-for="mode in activeWorkflow.trigger_modes || []" :key="mode">{{ triggerText(mode) }}</span>
              </div>
              <div class="closure-list">
                <div v-for="mode in activeWorkflow.trigger_modes || []" :key="mode" :title="triggerClosure(mode).hint">
                  <b>{{ triggerText(mode) }}</b>
                  <span :class="triggerClosure(mode).status">{{ triggerClosure(mode).text }}</span>
                </div>
                <div v-if="activeWorkflow.workflow_agents?.length">
                  <b>绑定员工</b>
                  <span class="ready">{{ activeWorkflow.workflow_agents.map((agent: any) => agent.name).join('、') }}</span>
                </div>
              </div>
              <div class="node-list">
                <div v-for="node in activeNodes" :key="node.id">
                  <b>{{ node.name }}</b>
                  <span>{{ node.type }}</span>
                </div>
              </div>
            </div>
          </div>
          <div v-if="canRun(activeWorkflow)" class="run-card">
            <textarea v-model="runQuery" class="form-input" rows="3" />
            <div class="row-actions">
              <button class="btn btn-primary" :disabled="running || !runQuery.trim()" @click="runWorkflow">
                {{ running ? '运行中...' : '运行工作流' }}
              </button>
            </div>
            <div v-if="runResult" class="run-result">
              <strong>结果摘要</strong>
              <p v-if="runResult.admin_summary?.skipped_steps" class="run-warning">
                {{ runResult.admin_summary.skipped_steps }}/{{ runResult.admin_summary.node_count || runResult.steps?.length || 0 }}
                个节点尚未接入真实执行逻辑（灰色 · 仅做流程演示），不代表运行出错。
              </p>
              <p>{{ runResult.natural_language_advice }}</p>
              <div v-if="runResult.steps?.length" class="step-list">
                <div v-for="step in runResult.steps" :key="step.id" :class="step.status">
                  <span>{{ step.name }}</span>
                  <b>{{ step.action }}</b>
                  <small>{{ step.status === 'skipped' ? '未接入真实逻辑' : step.status }} · {{ step.duration_ms || 0 }}ms</small>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div v-else class="modal-body">
          <div v-if="modalMode === 'ai'" class="ai-builder">
            <p>
              工作流生成会根据业务目标生成 code、类型、触发方式、Definition JSON 和 Mermaid 图例。生成结果是草稿，管理员保存并启用后，可由内置执行器按安全 action 自动运行。
            </p>
            <textarea v-model="builderPrompt" class="form-input" rows="4" placeholder="描述你想要的业务闭环，例如：当学生频繁搜索考公政策时，自动检索政策、生成备考计划，并沉淀到画像。" />
            <button class="btn btn-primary" :disabled="drafting || !builderPrompt.trim()" @click="generateDraft">
              {{ drafting ? '生成中...' : '生成工作流草稿' }}
            </button>
          </div>

          <div class="form-grid">
            <label>
              <span>Code</span>
              <input v-model="form.code" class="form-input" :disabled="modalMode === 'edit'" />
            </label>
            <label>
              <span>名称</span>
              <input v-model="form.name" class="form-input" />
            </label>
            <label>
              <span>类型</span>
              <input v-model="form.workflow_type" class="form-input" list="workflow-type-options" placeholder="可选择，也可输入自定义类型，如 scholarship" />
              <datalist id="workflow-type-options">
                <option v-for="item in workflowTypeOptions" :key="item.value" :value="item.value">{{ item.label }}</option>
              </datalist>
            </label>
            <label>
              <span>状态</span>
              <select v-model="form.status" class="form-input">
                <option value="draft">草稿</option>
                <option value="active">启用</option>
                <option value="disabled">停用</option>
              </select>
            </label>
            <label>
              <span>来源</span>
              <input v-model="form.source" class="form-input" />
            </label>
            <label>
              <span>版本</span>
              <input v-model="form.version" class="form-input" />
            </label>
          </div>

          <label class="field-block">
            <span>描述</span>
            <textarea v-model="form.description" class="form-input" rows="3" />
          </label>

          <section class="field-block trigger-editor">
            <div class="field-row">
              <span>触发器</span>
              <small>决定这个工作流允许从哪些入口启动，可选择预设，也可添加自定义触发器。</small>
            </div>
            <div class="trigger-options">
              <button
                v-for="item in triggerOptions"
                :key="item.value"
                type="button"
                class="trigger-chip"
                :class="{ active: triggerModes.includes(item.value) }"
                @click="toggleTrigger(item.value)"
              >
                <b>{{ item.label }}</b>
                <span>{{ item.description }}</span>
              </button>
            </div>
            <div class="custom-trigger-row">
              <input
                v-model="customTrigger"
                class="form-input"
                list="trigger-mode-options"
                placeholder="自定义触发器，如 schedule_daily / webhook_coze"
                @keyup.enter="addCustomTrigger"
              />
              <datalist id="trigger-mode-options">
                <option v-for="item in triggerModeOptions" :key="item.value" :value="item.value">{{ item.label }}</option>
              </datalist>
              <button type="button" class="btn" :disabled="!customTrigger.trim()" @click="addCustomTrigger">添加</button>
            </div>
            <div class="selected-triggers">
              <span v-for="mode in triggerModes" :key="mode">
                {{ triggerText(mode) }}
                <button type="button" @click="removeTrigger(mode)">×</button>
              </span>
              <em v-if="!triggerModes.length">未配置触发器，保存前请至少添加一个。</em>
            </div>
          </section>

          <div class="editor-grid">
            <label>
              <span>Mermaid</span>
              <textarea v-model="form.mermaid" class="form-input code-area" rows="12" @input="renderFormPreview" />
            </label>
            <div>
              <span class="field-label">预览</span>
              <div class="mermaid-full preview-pane" v-html="formPreviewHtml || '<span>输入 Mermaid 后预览</span>'"></div>
            </div>
          </div>

          <label class="field-block">
            <span>Definition JSON</span>
            <textarea v-model="definitionText" class="form-input code-area" rows="8" />
            <small>Definition 会保存工作流结构、节点和 action。支持的 action 包括 trigger、load_persona、rag_search、match_jobs、llm、record_event、process_persona、notify_user、output。</small>
          </label>

          <div class="modal-actions">
            <button class="btn btn-primary" :disabled="saving" @click="saveWorkflow">
              {{ saving ? '保存中...' : '保存工作流' }}
            </button>
            <button class="btn" @click="closeDrawer">取消</button>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import mermaid from 'mermaid'
import api from '../../api'
import { sanitizeMermaidSvg } from '../../utils/mermaidSecurity'
import { formatBeijingTime } from '../../utils/time'

mermaid.initialize({
  startOnLoad: false,
  securityLevel: 'strict',
  // 语法错误时不要往 document.body 注入 "Syntax error in text" 错误图，
  // 否则该节点不随路由销毁，会一直浮在其他页面上
  suppressErrorRendering: true,
  theme: 'base',
  themeVariables: {
    primaryColor: '#f7f7f4',
    primaryTextColor: '#24303a',
    primaryBorderColor: '#9aa7b3',
    lineColor: '#7f8a94',
    secondaryColor: '#eef3f8',
    tertiaryColor: '#ffffff',
    fontFamily: 'Inter, "Microsoft YaHei", sans-serif',
  },
})

const emptyForm = () => ({
  code: '',
  name: '',
  workflow_type: 'integration',
  source: 'admin',
  version: '0.1.0',
  description: '',
  trigger_modes: ['agent_panel', 'admin_manual'],
  definition: { nodes: [], edges: [], input_schema: {}, output_schema: {} },
  mermaid: 'flowchart LR\n  A["触发"] --> B["处理"]\n  B --> C["输出"]\n',
  status: 'draft',
})

const status = ref<any>({})
const workflowList = ref<any[]>([])
const runs = ref<any[]>([])
const activeWorkflow = ref<any>(null)
const diagramHtml = ref<Record<string, string>>({})
const formPreviewHtml = ref('')
const runQuery = ref('我是软件工程应届生，想在成都找 Java 后端，有什么政策和岗位建议？')
const runResult = ref<any>(null)
const running = ref(false)
const message = ref('')
const keyword = ref('')
const typeFilter = ref('')
const statusFilter = ref('')
const drawerOpen = ref(false)
const modalMode = ref<'detail' | 'create' | 'edit' | 'ai'>('detail')
const form = ref<any>(emptyForm())
const definitionText = ref('')
const triggerModes = ref<string[]>([])
const customTrigger = ref('')
const builderPrompt = ref('')
const saving = ref(false)
const drafting = ref(false)
const bindingAgent = ref(false)
const deleting = ref(false)
let renderSeq = 0

const persona = computed(() => status.value.persona || {})
const knowledge = computed(() => status.value.knowledge || {})
const vectorDb = computed(() => status.value.vector_db || {})
const workers = computed(() => status.value.workers || {})
const activeNodes = computed(() => activeWorkflow.value?.definition?.nodes || [])
const baseWorkflowTypes = [
  { value: 'integration', label: '集成工作流' },
  { value: 'persona', label: '画像工作流' },
  { value: 'rag', label: 'RAG 工作流' },
  { value: 'system', label: '系统工作流' },
  { value: 'agentic_business', label: 'AI 业务工作流' },
]
const workflowTypeOptions = computed(() => {
  const map = new Map(baseWorkflowTypes.map(item => [item.value, item.label]))
  workflowList.value.forEach(item => {
    if (item.workflow_type && !map.has(item.workflow_type)) map.set(item.workflow_type, item.workflow_type)
  })
  if (form.value.workflow_type && !map.has(form.value.workflow_type)) map.set(form.value.workflow_type, form.value.workflow_type)
  return Array.from(map.entries()).map(([value, label]) => ({ value, label }))
})
const triggerOptions = [
  { value: 'chat_mention', label: '群聊 @', description: '需绑定数字员工' },
  { value: 'agent_panel', label: '数字员工', description: '需绑定数字员工' },
  { value: 'admin_manual', label: '管理员', description: '后台可直接试运行' },
  { value: 'event_sink', label: '事件沉淀', description: '画像事件链路可用' },
  { value: 'batch', label: '批处理', description: '规划中 · 待建设批处理调度器' },
  { value: 'schedule_daily', label: '每日定时', description: '规划中 · 待建设定时调度器' },
  { value: 'webhook', label: 'Webhook', description: '规划中 · 待建设外部入口' },
]
const triggerModeOptions = computed(() => {
  const map = new Map(triggerOptions.map(item => [item.value, item.label]))
  workflowList.value.forEach(item => (item.trigger_modes || []).forEach((mode: string) => {
    if (mode && !map.has(mode)) map.set(mode, mode)
  }))
  triggerModes.value.forEach(mode => {
    if (mode && !map.has(mode)) map.set(mode, mode)
  })
  return Array.from(map.entries()).map(([value, label]) => ({ value, label }))
})
const filteredWorkflows = computed(() => workflowList.value.filter(item => {
  const text = `${item.name} ${item.code} ${item.description}`.toLowerCase()
  return (!keyword.value || text.includes(keyword.value.toLowerCase()))
    && (!typeFilter.value || item.workflow_type === typeFilter.value)
    && (!statusFilter.value || item.status === statusFilter.value)
}))
const modalTitle = computed(() => {
  if (modalMode.value === 'create') return '创建工作流'
  if (modalMode.value === 'edit') return '编辑工作流'
  if (modalMode.value === 'ai') return '工作流生成'
  return activeWorkflow.value?.name || '工作流详情'
})
const modalSubtitle = computed(() => {
  if (modalMode.value === 'detail') return activeWorkflow.value?.description || ''
  return '创建后会进入工作流库，可继续编辑、上线或接入执行器。'
})

watch(() => form.value.mermaid, () => renderFormPreview())

async function fetchStatus() {
  try {
    const res: any = await api.get('/api/v1/admin/workflows/status')
    status.value = res.data || {}
  } catch {
    status.value = { persona: {}, knowledge: {}, vector_db: {}, workers: {} }
  }
}

async function fetchWorkflows() {
  const res: any = await api.get('/api/v1/workflows')
  workflowList.value = res.data || []
  await renderWorkflowDiagrams()
}

async function fetchRuns() {
  const res: any = await api.get('/api/v1/workflows/runs')
  runs.value = res.data || []
}

function runSummary(run: any) {
  const summary = run?.admin_summary || {}
  if (summary.workflowCode === 'careerloop_intervention_workflow_v1') {
    const outcome = run.status === 'running'
      ? '下发中 / 待确认'
      : (run.status === 'success'
          ? (summary.created === false ? '幂等复用' : '已下发')
          : '下发失败')
    return `CareerLoop 学生 #${summary.targetWebsiteUserId} · ${summary.skill || '成长任务'} · ${outcome}`
  }
  return `${summary.rag_hit_count || 0} 政策 / ${summary.job_hit_count || 0} 岗位`
}

async function refreshAll() {
  message.value = ''
  const results = await Promise.allSettled([fetchStatus(), fetchWorkflows(), fetchRuns()])
  if (results.some(item => item.status === 'rejected')) message.value = '部分数据加载失败'
}

async function renderWorkflowDiagrams() {
  await nextTick()
  const rendered: Record<string, string> = {}
  for (const item of workflowList.value) {
    if (!item.code || !item.mermaid) continue
    rendered[item.code] = await renderMermaid(item.mermaid, item.code)
  }
  diagramHtml.value = rendered
}

async function renderMermaid(code: string, key = 'preview') {
  const id = `workflow_${key.replace(/[^a-zA-Z0-9_]/g, '_')}_${renderSeq++}`
  try {
    const { svg } = await mermaid.render(id, code)
    return sanitizeMermaidSvg(svg)
  } catch {
    // 渲染失败时清掉 mermaid 遗留在 body 上的临时节点，避免错误图残留在页面上
    document.getElementById(id)?.remove()
    document.getElementById(`d${id}`)?.remove()
    return `<pre>${escapeHtml(code)}</pre>`
  }
}

async function renderFormPreview() {
  formPreviewHtml.value = form.value.mermaid ? await renderMermaid(form.value.mermaid, 'form') : ''
}

function openDetail(item: any) {
  activeWorkflow.value = item
  modalMode.value = 'detail'
  runResult.value = null
  drawerOpen.value = true
}

function openCreate() {
  form.value = emptyForm()
  definitionText.value = JSON.stringify(form.value.definition, null, 2)
  triggerModes.value = [...form.value.trigger_modes]
  modalMode.value = 'create'
  drawerOpen.value = true
  renderFormPreview()
}

function openAiBuilder() {
  form.value = emptyForm()
  definitionText.value = JSON.stringify(form.value.definition, null, 2)
  triggerModes.value = [...form.value.trigger_modes]
  builderPrompt.value = ''
  modalMode.value = 'ai'
  drawerOpen.value = true
  renderFormPreview()
}

function startEdit(item: any) {
  form.value = JSON.parse(JSON.stringify(item))
  definitionText.value = JSON.stringify(form.value.definition || {}, null, 2)
  triggerModes.value = [...(form.value.trigger_modes || [])]
  modalMode.value = 'edit'
  renderFormPreview()
}

function duplicateWorkflow(item: any) {
  const copy = JSON.parse(JSON.stringify(item))
  copy.code = `${item.code}_v${Date.now().toString().slice(-6)}`
  copy.name = `${item.name} 副本`
  copy.version = '0.1.0'
  copy.status = 'draft'
  copy.source = 'admin'
  copy.protected = false
  copy.is_system = false
  if (copy.workflow_type === 'system') copy.workflow_type = 'agentic_business'
  if (copy.definition) {
    delete copy.definition.system_protected
    delete copy.definition.managed_by_system
    copy.definition.copied_from_system = item.code
  }
  form.value = copy
  definitionText.value = JSON.stringify(copy.definition || {}, null, 2)
  triggerModes.value = [...(copy.trigger_modes || [])]
  modalMode.value = 'create'
  renderFormPreview()
}

function closeDrawer() {
  drawerOpen.value = false
}

async function generateDraft() {
  drafting.value = true
  try {
    const res: any = await api.post('/api/v1/workflows/draft', {
      prompt: builderPrompt.value,
      workflow_type: form.value.workflow_type,
      trigger_modes: [...triggerModes.value],
    })
    if (res.code && res.code !== 200) {
      message.value = res.message || '工作流生成草稿失败'
      return
    }
    const draft = res.data || {}
    form.value = { ...emptyForm(), ...draft }
    definitionText.value = JSON.stringify(form.value.definition || {}, null, 2)
    triggerModes.value = [...(form.value.trigger_modes || [])]
    await renderFormPreview()
    message.value = res.message || '已生成草稿'
  } catch {
    message.value = '工作流生成草稿失败'
  } finally {
    drafting.value = false
  }
}

async function saveWorkflow() {
  saving.value = true
  try {
    let definition = {}
    try {
      definition = definitionText.value.trim() ? JSON.parse(definitionText.value) : {}
    } catch {
      message.value = 'Definition JSON 格式错误'
      return
    }
    const payload = {
      ...form.value,
      trigger_modes: [...triggerModes.value],
      definition,
    }
    if (!payload.code || !payload.name) {
      message.value = 'Code 和名称不能为空'
      return
    }
    if (!payload.trigger_modes.length) {
      message.value = '请至少配置一个触发器'
      return
    }
    if (modalMode.value === 'edit') {
      const res: any = await api.put(`/api/v1/workflows/${payload.code}`, payload)
      if (res.code && res.code !== 200) {
        message.value = res.message || '保存失败'
        return
      }
      message.value = res.message || '工作流已更新'
    } else {
      const res: any = await api.post('/api/v1/workflows', payload)
      if (res.code && res.code !== 200) {
        message.value = res.message || '保存失败'
        return
      }
      message.value = res.message || '工作流已创建'
    }
    await fetchWorkflows()
    const next = workflowList.value.find(item => item.code === payload.code)
    if (next) activeWorkflow.value = next
    modalMode.value = next ? 'detail' : 'create'
  } catch (error: any) {
    message.value = error?.response?.data?.message || '保存失败'
  } finally {
    saving.value = false
  }
}

async function bindWorkflowAgent(item: any) {
  if (!item?.code) return
  bindingAgent.value = true
  try {
    const res: any = await api.post(`/api/v1/workflows/${item.code}/agent`)
    if (res.code && res.code !== 200) {
      message.value = res.message || '数字员工入口补齐失败'
      return
    }
    message.value = `${res.message || '已补齐数字员工入口'}：${res.data?.agent_name || ''}`
    await fetchWorkflows()
    activeWorkflow.value = workflowList.value.find(workflow => workflow.code === item.code) || item
  } catch (error: any) {
    message.value = error?.response?.data?.message || '数字员工入口补齐失败'
  } finally {
    bindingAgent.value = false
  }
}

function canRun(item: any) {
  return item?.status === 'active' && item?.definition?.execution_mode !== 'external_endpoint'
}

function runDisabledHint(item: any) {
  if (canRun(item)) return ''
  if (item?.definition?.execution_mode === 'external_endpoint') {
    return '该工作流由学生成长洞察页的真实业务入口触发，不支持通用试运行。'
  }
  return '工作流未启用（草稿/已停用），请先编辑并保存为启用状态后再试运行。'
}

async function deleteWorkflow(item: any) {
  if (!item?.code || isProtected(item)) return
  if (!confirm(`确认删除工作流「${item.name}」？删除后不可恢复；若已有运行记录会自动改为停用。`)) return
  deleting.value = true
  try {
    const res: any = await api.delete(`/api/v1/workflows/${item.code}`)
    if (res.code && res.code !== 200) {
      message.value = res.message || '删除失败'
      await fetchWorkflows()
      return
    }
    message.value = res.message || '工作流已删除'
    closeDrawer()
    await refreshAll()
  } catch (error: any) {
    message.value = error?.response?.data?.message || '工作流删除失败'
  } finally {
    deleting.value = false
  }
}

function isProtected(item: any) {
  return !!(item?.protected || item?.is_system || item?.workflow_type === 'system' || item?.definition?.system_protected || item?.definition?.managed_by_system)
}

function needsWorkflowAgent(item: any) {
  const modes = item?.trigger_modes || []
  return item?.status === 'active'
    && (modes.includes('agent_panel') || modes.includes('chat_mention'))
    && !(item.workflow_agents || []).some((agent: any) => agent.status === 'active')
}

function triggerClosure(mode: string) {
  if (mode === 'admin_manual' && activeWorkflow.value?.definition?.execution_mode === 'external_endpoint') {
    return { status: 'ready', text: '成长洞察业务入口已接入', hint: '由下发成长任务按钮触发并留下审计记录。' }
  }
  const ready: Record<string, string> = {
    admin_manual: '后台试运行已接入',
    event_sink: '画像事件链路已接入',
    agent_panel: '需绑定数字员工入口',
    chat_mention: '需绑定数字员工入口',
  }
  // 注意："规划中"不代表工作流本身异常——这里说明的是该触发通道（定时批处理/Webhook 等）
  // 对应的基础设施尚未建设，工作流的其它入口（如后台试运行、事件触发）不受影响。
  const planned: Record<string, string> = {
    batch: '规划中 · 批处理调度器',
    schedule_daily: '规划中 · 定时调度器',
    webhook: '规划中 · Webhook 路由',
  }
  const plannedHint = '该触发通道对应的基础设施尚未建设，不影响工作流通过其他入口（如后台试运行、事件触发）正常使用。'
  if (planned[mode]) return { status: 'planned', text: planned[mode], hint: plannedHint }
  if ((mode === 'agent_panel' || mode === 'chat_mention') && activeWorkflow.value?.workflow_agents?.some((agent: any) => agent.status === 'active')) {
    return { status: 'ready', text: '已绑定数字员工入口', hint: '' }
  }
  if (ready[mode]) return { status: mode.includes('agent') || mode.includes('mention') ? 'action' : 'ready', text: ready[mode], hint: '' }
  return { status: 'custom', text: '自定义触发器，需确认执行入口', hint: '该触发方式为自定义配置，请确认已有对应服务负责实际执行。' }
}


async function runWorkflow() {
  if (!activeWorkflow.value || !runQuery.value.trim()) return
  running.value = true
  runResult.value = null
  try {
    const res: any = await api.post(`/api/v1/workflows/${activeWorkflow.value.code}/run`, {
      query: runQuery.value,
      trigger_mode: 'admin_manual'
    })
    if (res.code && res.code !== 200) {
      message.value = res.message || '工作流运行失败'
      return
    }
    runResult.value = res.data || {}
    message.value = res.message && res.message !== 'success' ? res.message : ''
    await fetchRuns()
  } catch (error: any) {
    message.value = error?.response?.data?.message || '工作流运行失败'
  } finally {
    running.value = false
  }
}

function typeText(type: string) {
  return workflowTypeOptions.value.find(item => item.value === type)?.label || type || '-'
}

function statusText(status: string) {
  const map: Record<string, string> = { active: '启用', draft: '草稿', disabled: '停用' }
  return map[status] || status || '-'
}

function triggerText(mode: string) {
  const map: Record<string, string> = {
    chat_mention: '群聊 @',
    agent_panel: '数字员工',
    admin_manual: '管理员',
    batch: '批处理',
    event_sink: '事件沉淀',
    schedule_daily: '每日定时',
    webhook: 'Webhook'
  }
  return map[mode] || mode || '-'
}

function normalizeTrigger(value: string) {
  return value.trim().replace(/\s+/g, '_')
}

function toggleTrigger(mode: string) {
  if (triggerModes.value.includes(mode)) {
    removeTrigger(mode)
  } else {
    triggerModes.value = [...triggerModes.value, mode]
  }
}

function addCustomTrigger() {
  const mode = normalizeTrigger(customTrigger.value)
  if (!mode) return
  if (!triggerModes.value.includes(mode)) {
    triggerModes.value = [...triggerModes.value, mode]
  }
  customTrigger.value = ''
}

function removeTrigger(mode: string) {
  triggerModes.value = triggerModes.value.filter(item => item !== mode)
}

function briefDescription(value: string) {
  if (!value) return '暂无描述'
  return value.length > 48 ? `${value.slice(0, 48)}...` : value
}

function escapeHtml(value: string) {
  return value.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#039;')
}

function formatDate(value: string) {
  return formatBeijingTime(value)
}

onMounted(refreshAll)
</script>

<style scoped>
.toolbar,
.library-toolbar,
.workflow-top,
.workflow-meta,
.modal-head,
.modal-actions,
.row-actions {
  display: flex;
  gap: 12px;
}

.toolbar {
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 18px;
}

.toolbar h2 { margin: 0 0 4px; font-size: 20px; }
.toolbar p,
.muted {
  color: var(--text-tertiary);
  font-size: 13px;
  margin: 0;
}

.toolbar-actions { flex-wrap: wrap; justify-content: flex-end; }

.status-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}

.status-strip div,
.health-lines div,
.info-list div {
  border: 1px solid var(--border-light);
  background: var(--bg-secondary);
  padding: 10px 12px;
}

.status-strip span,
.health-lines span,
.info-list span {
  display: block;
  color: var(--text-tertiary);
  font-size: 12px;
  margin-bottom: 4px;
}

.status-strip strong,
.health-lines strong,
.info-list strong {
  display: block;
  overflow-wrap: anywhere;
}

.library-toolbar {
  align-items: center;
  margin-bottom: 16px;
}

.library-toolbar input { flex: 1; min-width: 260px; }
.library-toolbar select { width: 150px; }

.notice,
.empty-state {
  margin-bottom: 16px;
  padding: 10px 12px;
}

.notice {
  border: 1px solid var(--border-color);
  color: var(--text-secondary);
  background: var(--bg-secondary);
}

.workflow-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 18px;
  align-items: stretch;
}

.workflow-card {
  text-align: left;
  cursor: pointer;
  border-radius: 6px;
  background: var(--bg-primary);
  color: inherit;
  min-height: 272px;
  display: flex;
  flex-direction: column;
}

.workflow-card:hover {
  border-color: var(--primary);
  box-shadow: 0 8px 26px rgba(68, 93, 123, 0.12);
}

.workflow-top,
.workflow-meta {
  justify-content: space-between;
  align-items: center;
}

.workflow-badges {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.workflow-name {
  display: block;
  margin-top: 12px;
  font-size: 16px;
}

.workflow-code {
  display: block;
  margin-top: 4px;
  color: var(--text-tertiary);
  font-size: 12px;
}

.workflow-card p {
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.65;
  min-height: 42px;
  margin: 8px 0 10px;
}

.workflow-meta {
  color: var(--text-tertiary);
  font-size: 12px;
}

.type-pill,
.status-pill,
.trigger-row span {
  border: 1px solid var(--border-color);
  padding: 3px 8px;
  font-size: 12px;
  color: var(--text-secondary);
  white-space: nowrap;
}

.status-pill.active { color: var(--success); border-color: rgba(70, 130, 80, .35); }
.status-pill.draft { color: var(--accent-gold); border-color: rgba(184, 151, 90, .42); }
.status-pill.disabled { color: var(--text-tertiary); }
.type-pill.protected {
  color: var(--accent-vermilion);
  border-color: rgba(190, 83, 54, .35);
  background: rgba(190, 83, 54, .06);
}

.mermaid-preview {
  flex: 1;
  min-height: 118px;
  margin-top: 12px;
  padding: 8px;
  border: 1px solid var(--border-light);
  background: var(--bg-secondary);
  overflow: hidden;
}

.mermaid-preview :deep(svg),
.mermaid-full :deep(svg) {
  width: 100%;
  height: 100%;
  max-width: none;
}

.split-grid,
.detail-grid,
.editor-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.25fr) minmax(320px, .75fr);
  gap: 16px;
  margin-bottom: 16px;
}

.runs-table-wrap {
  max-height: 300px;
  overflow: auto;
  border-top: 1px solid var(--border-light);
}

.runs-table-wrap .data-table {
  margin-top: 0;
}

.runs-table-wrap thead th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--bg-primary);
}

.health-lines,
.info-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.modal-mask {
  position: fixed;
  inset: 0;
  z-index: 300;
  background: rgba(18, 24, 32, .38);
  display: flex;
  justify-content: flex-end;
}

.workflow-modal {
  width: min(1080px, calc(100vw - 72px));
  height: 100vh;
  background: var(--bg-primary);
  border-left: 1px solid var(--border-color);
  box-shadow: -18px 0 40px rgba(0, 0, 0, .12);
  overflow-y: auto;
}

.modal-head {
  position: sticky;
  top: 0;
  z-index: 2;
  justify-content: space-between;
  align-items: flex-start;
  padding: 22px 24px 16px;
  border-bottom: 1px solid var(--border-light);
  background: var(--bg-primary);
}

.modal-head h3 {
  margin: 8px 0 6px;
  font-size: 20px;
}

.modal-head p {
  margin: 0;
  color: var(--text-secondary);
  line-height: 1.7;
}

.icon-button {
  width: 34px;
  height: 34px;
  border: 1px solid var(--border-color);
  background: var(--bg-primary);
  cursor: pointer;
  font-size: 22px;
}

.modal-body { padding: 20px 24px 28px; }
.modal-actions { align-items: center; flex-wrap: wrap; margin-bottom: 14px; }

.mermaid-full {
  height: 360px;
  padding: 12px;
  background: var(--bg-secondary);
  border: 1px solid var(--border-light);
  overflow: auto;
}

.preview-pane { height: 286px; }

.mermaid-box {
  margin-top: 12px;
  font-size: 13px;
}

.mermaid-box pre {
  white-space: pre-wrap;
  background: var(--bg-secondary);
  padding: 12px;
  overflow: auto;
}

.trigger-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 12px 0;
}

.closure-list {
  display: grid;
  gap: 8px;
  margin: 12px 0;
}

.closure-list div {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  align-items: center;
  border: 1px solid var(--border-light);
  background: var(--bg-secondary);
  padding: 8px 10px;
}

.closure-list b {
  font-size: 13px;
}

.closure-list span {
  color: var(--text-tertiary);
  font-size: 12px;
  text-align: right;
}

.closure-list span.ready {
  color: var(--success);
}

.closure-list span.action {
  color: var(--accent-gold);
}

.closure-list span.planned,
.closure-list span.custom {
  color: var(--text-tertiary);
}

.node-list {
  display: grid;
  gap: 8px;
  max-height: 290px;
  overflow: auto;
}

.node-list div {
  border: 1px solid var(--border-light);
  background: var(--bg-secondary);
  padding: 10px 12px;
}

.node-list b,
.node-list span {
  display: block;
}

.node-list span {
  color: var(--text-tertiary);
  font-size: 12px;
  margin-top: 3px;
}

.run-card,
.ai-builder {
  border: 1px solid var(--border-light);
  padding: 14px;
  background: var(--bg-secondary);
  margin-bottom: 16px;
}

.ai-builder p,
.field-block small {
  margin: 0 0 10px;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.7;
}

.field-block small {
  margin: 0;
}

.run-card textarea {
  resize: vertical;
  margin-bottom: 10px;
}

.run-result {
  margin-top: 12px;
  border-top: 1px solid var(--border-light);
  padding-top: 12px;
}

.run-result p {
  color: var(--text-secondary);
  line-height: 1.8;
  white-space: pre-wrap;
}

.step-list {
  display: grid;
  gap: 6px;
  margin-top: 12px;
}

.step-list div {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  align-items: center;
  gap: 8px;
  border: 1px solid var(--border-light);
  background: var(--bg-primary);
  padding: 8px 10px;
  font-size: 12px;
}

.step-list div.failed {
  border-color: rgba(170, 70, 70, .4);
}

.step-list div.skipped {
  border-color: var(--border-light);
  color: var(--text-tertiary);
  opacity: .75;
}

.run-warning {
  color: var(--accent-gold);
  font-size: 12px;
  margin: 0 0 8px;
}

.run-partial-tag {
  display: inline-block;
  margin-left: 4px;
  padding: 1px 5px;
  font-size: 11px;
  color: var(--accent-gold);
  border: 1px solid rgba(184, 151, 90, .42);
}

.step-list span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.step-list b {
  color: var(--text-secondary);
  font-weight: 600;
}

.step-list small {
  color: var(--text-tertiary);
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.form-grid label,
.field-block,
.editor-grid label {
  display: grid;
  gap: 6px;
  color: var(--text-secondary);
  font-size: 13px;
}

.field-block {
  margin-top: 12px;
}

.field-row {
  display: grid;
  gap: 3px;
}

.field-label {
  display: block;
  margin-bottom: 6px;
  color: var(--text-secondary);
  font-size: 13px;
}

.trigger-editor {
  border: 1px solid var(--border-light);
  background: var(--bg-secondary);
  padding: 14px;
}

.trigger-options {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}

.trigger-chip {
  border: 1px solid var(--border-color);
  background: var(--bg-primary);
  color: var(--text-primary);
  text-align: left;
  padding: 9px 10px;
  cursor: pointer;
  border-radius: 4px;
}

.trigger-chip.active {
  border-color: var(--primary);
  background: rgba(62, 92, 128, .09);
  box-shadow: inset 3px 0 0 var(--primary);
}

.trigger-chip b,
.trigger-chip span {
  display: block;
}

.trigger-chip b {
  font-size: 12px;
  margin-bottom: 4px;
}

.trigger-chip span {
  color: var(--text-tertiary);
  font-size: 12px;
  line-height: 1.5;
}

.custom-trigger-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 8px;
  margin-top: 10px;
}

.selected-triggers {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}

.selected-triggers span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 1px solid var(--border-color);
  background: var(--bg-primary);
  padding: 4px 8px;
  color: var(--text-secondary);
  font-size: 12px;
}

.selected-triggers button {
  border: 0;
  background: transparent;
  color: var(--text-tertiary);
  cursor: pointer;
  font-size: 14px;
  line-height: 1;
  padding: 0;
}

.selected-triggers em {
  color: var(--text-tertiary);
  font-style: normal;
  font-size: 13px;
}

.code-area {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px;
}

@media (max-width: 1280px) {
  .workflow-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .trigger-options { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}

@media (max-width: 900px) {
  .workflow-grid,
  .split-grid,
  .detail-grid,
  .editor-grid,
  .status-strip,
  .form-grid {
    grid-template-columns: 1fr;
  }
  .library-toolbar,
  .toolbar {
    display: grid;
  }
  .library-toolbar input,
  .library-toolbar select {
    width: 100%;
    min-width: 0;
  }
  .workflow-modal {
    width: 100vw;
  }
  .trigger-options,
  .custom-trigger-row {
    grid-template-columns: 1fr;
  }
}
</style>
