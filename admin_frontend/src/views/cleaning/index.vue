<template>
  <div class="cleaning-page page-container">
    <div class="page-head">
      <div>
        <h2 class="section-title">数据清洗</h2>
        <p class="page-subtitle">从业务场景生成清洗工作流，执行后直接查看本批次清洗前后样本。</p>
      </div>
      <div class="head-actions">
        <button class="btn" @click="refreshAll">刷新</button>
        <button class="btn" @click="runPipeline">直接清洗岗位数据</button>
      </div>
    </div>

    <div class="status-rail">
      <div><span>待岗位清洗</span><strong>{{ stats.pending_raw || 0 }}</strong><small>共 {{ stats.total_raw || 0 }} 条原始数据</small></div>
      <div><span>已入库</span><strong>{{ stats.total_cleaned || 0 }}</strong><small>岗位库 / 知识库可消费</small></div>
      <div><span>规则</span><strong>{{ enabledRules }}/{{ rules.length }}</strong><small>参与本页清洗策略</small></div>
      <div><span>运行</span><strong>{{ runRecords.length }}</strong><small>{{ lastRun ? statusText(lastRun.status) : '暂无记录' }}</small></div>
    </div>

    <div class="automation-strip">
      <span><strong>自动清洗</strong>{{ autoStatusText }}</span>
      <span>关联工作流 {{ cleaningWorkflows.length }} 个</span>
      <span>正在处理 {{ automationStatus.running_count || 0 }} 个</span>
      <span>待清洗 {{ automationStatus.pending_raw || 0 }} 条</span>
      <span>待处理任务 {{ automationStatus.pending_tasks || cleaningTasks.length || 0 }} 个</span>
    </div>

    <div class="workbench">
      <section class="card task-card">
        <div class="card-header compact-header">
          <span class="card-title">清洗任务</span>
          <span class="muted">{{ cleaningTasks.length ? `${cleaningTasks.length} 个待处理` : `${scenarios.length} 类场景` }}</span>
        </div>

        <div v-if="cleaningTasks.length" class="cleaning-task-list">
          <article v-for="item in cleaningTasks" :key="item.id" class="cleaning-task-item" :class="item.priority">
            <div>
              <strong>{{ item.title }}</strong>
              <small>{{ taskTypeText(item.data_type) }} · {{ item.reason }}</small>
            </div>
            <div class="task-actions">
              <button class="btn btn-text btn-xs" @click="useCleaningTask(item)">Agent 制定</button>
              <button class="btn btn-text btn-xs" @click="closeCleaningTask(item, 'ignored')">忽略</button>
            </div>
          </article>
        </div>

        <div v-else class="scenario-list">
          <button v-for="item in scenarios" :key="item.key" class="scenario-row" :class="{ active: activeScenario === item.key }" @click="chooseScenario(item.key)">
            <span><strong>{{ item.title }}</strong><small>{{ item.desc }}</small></span>
            <em>{{ item.action }}</em>
          </button>
        </div>

        <label class="form-group">
          <span class="form-label">清洗目标</span>
          <textarea v-model="planForm.objective" class="form-input" rows="4" />
        </label>

        <div class="field-grid">
          <label><span>数据规模</span><select v-model="planForm.scale" class="form-input"><option value="small">少量试跑</option><option value="medium">日常批量</option><option value="large">大量文档</option><option value="very_large">超大规模</option></select></label>
          <label><span>结果去向</span><select v-model="resultTarget" class="form-input" @change="syncTarget"><option value="job_dwd">岗位库</option><option value="rag">知识库</option><option value="dedup">去重产物</option><option value="export">导出文件</option></select></label>
        </div>

        <label class="form-group">
          <span class="form-label">特别要求</span>
          <input v-model="planForm.constraints" class="form-input" placeholder="例如：先抽样审核；记录过滤原因；涉及用户数据先脱敏。" />
        </label>

        <div class="rules-inline">
          <div>
            <strong>当前规则与工作流</strong>
            <p>{{ enabledRules }} 条规则启用，{{ cleaningWorkflows.length }} 个清洗工作流可调用。</p>
          </div>
          <button class="btn btn-sm" @click="showRules = !showRules">{{ showRules ? '收起规则' : '管理规则' }}</button>
        </div>
        <div v-if="showRules" class="rule-panel">
          <div class="rule-toolbar">
            <span class="muted">工作流负责调度，规则负责字段处理</span>
            <button class="btn btn-sm btn-primary" @click="openRuleDialog">新建规则</button>
          </div>
          <div class="workflow-chip-list">
            <span v-for="workflow in cleaningWorkflows" :key="workflow.code">{{ workflow.name || workflow.code }}</span>
            <span v-if="!cleaningWorkflows.length">暂无已保存清洗工作流</span>
          </div>
          <div class="rule-list">
            <div v-for="rule in rules" :key="rule.id" class="rule-item" :class="{ disabled: !rule.enabled }">
              <span><strong>{{ rule.name }}</strong><small>{{ fieldLabel(rule.field) }} · {{ ruleTypeLabel(rule.rule_type) }}</small></span>
              <span class="rule-actions">
                <button class="btn btn-text btn-xs" @click="toggleRule(rule)">{{ rule.enabled ? '禁用' : '启用' }}</button>
                <button class="btn btn-text btn-xs" @click="editRule(rule)">编辑</button>
              </span>
            </div>
          </div>
        </div>

        <button class="btn btn-primary full-btn" :disabled="planning || !planForm.objective.trim()" @click="generatePlan">
          {{ planning ? '正在生成...' : '生成清洗工作流草稿' }}
        </button>
        <div v-if="planMessage" class="inline-message">{{ planMessage }}</div>
      </section>

      <section class="card plan-card">
        <div class="card-header compact-header">
          <span class="card-title">方案与运行</span>
          <span class="status-pill" :class="{ ready: savedWorkflow }">{{ savedWorkflow ? '已保存' : '草稿' }}</span>
        </div>

        <div v-if="!plan" class="empty-state">
          <strong>还没有清洗方案</strong>
          <p>左侧选择场景后生成工作流草稿，再保存并运行。</p>
        </div>
        <template v-else>
          <div class="plan-summary">
            <span class="toolkit-pill">{{ businessToolkitName(plan.recommended_toolkit) }}</span>
            <div><strong>{{ plan.title || '数据清洗工作流草稿' }}</strong><p>{{ plan.summary }}</p></div>
          </div>

          <div class="step-strip">
            <span v-for="(step, index) in normalizedStages.slice(0, 4)" :key="index"><em>{{ index + 1 }}</em>{{ step.name }}</span>
          </div>

          <div class="workflow-line">
            <div>
              <strong>{{ workflowDraft?.name || savedWorkflow?.name || '尚未保存为工作流' }}</strong>
              <small>{{ workflowDraft?.code || savedWorkflow?.code || '保存后可运行和追踪记录' }}</small>
            </div>
            <div class="head-actions">
              <button class="btn btn-primary" :disabled="savingWorkflow" @click="savePlanAsWorkflow">{{ savingWorkflow ? '保存中...' : savedWorkflow ? '更新' : '保存' }}</button>
              <button class="btn" :disabled="runningWorkflow" @click="runSavedWorkflow">{{ runningWorkflow ? '运行中...' : '运行' }}</button>
            </div>
          </div>

          <div v-if="lastRun" class="last-run">
            <div><span class="muted">最近运行</span><strong>{{ statusText(lastRun.status) }} · {{ executionModeText(lastRun.output_payload?.execution_mode) }}</strong></div>
            <div class="metric-line"><span>处理 {{ runSummary.total || 0 }}</span><span>入库 {{ runSummary.cleaned || 0 }}</span><span>去重 {{ runSummary.duplicates_skipped || 0 }}</span><span>非岗位拦截 {{ runSummary.rejected_non_job || 0 }}</span><span>错误 {{ runSummary.errors || 0 }}</span></div>
          </div>

          <details class="advanced-details">
            <summary>配置与验收点</summary>
            <div class="check-list"><span v-for="gate in normalizedGates" :key="gate">{{ gate }}</span></div>
            <div class="tabs">
              <button v-for="tab in tabs" :key="tab.key" class="tab-btn" :class="{ active: activeTab === tab.key }" @click="activeTab = tab.key">{{ tab.label }}</button>
              <button class="tab-btn" @click="copyActiveArtifact">复制</button>
            </div>
            <pre class="artifact"><code>{{ activeArtifact }}</code></pre>
          </details>
        </template>
      </section>
    </div>

    <section class="card ops-card">
      <div class="card-header compact-header">
        <div class="tabs flat-tabs">
          <button class="tab-btn" :class="{ active: opsTab === 'runs' }" @click="opsTab = 'runs'">运行记录</button>
          <button class="tab-btn" :class="{ active: opsTab === 'jobs' }" @click="opsTab = 'jobs'">业务预览</button>
        </div>
        <button class="btn btn-sm" @click="opsTab === 'runs' ? fetchWorkflowRuns() : fetchCleanedJobs()">刷新</button>
      </div>

      <table v-if="opsTab === 'runs'" class="data-table compact-table">
        <thead><tr><th>工作流</th><th>方式</th><th>状态</th><th>结果</th><th>时间</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="item in runRecords" :key="item.id">
            <td><strong>{{ item.workflow_name || item.workflow_code || '-' }}</strong><small>{{ item.workflow_code }}</small></td>
            <td>{{ executionModeText(item.output_payload?.execution_mode || item.admin_summary?.execution_mode) }}</td>
            <td><span class="tag" :class="item.status === 'success' ? 'tag-success' : 'tag-info'">{{ statusText(item.status) }}</span></td>
            <td>{{ resultText(item) }}</td>
            <td>{{ formatDate(item.finished_at || item.created_at) }}</td>
            <td><button class="btn btn-sm" @click="openRunDetail(item)">详情</button></td>
          </tr>
          <tr v-if="!runRecords.length"><td colspan="6" class="empty-cell">暂无运行记录。</td></tr>
        </tbody>
      </table>

      <table v-else class="data-table compact-table">
        <thead><tr><th>标题</th><th>公司</th><th>城市</th><th>分类</th></tr></thead>
        <tbody>
          <tr v-for="job in cleanedJobs" :key="job.id"><td>{{ job.title }}</td><td>{{ job.company || '-' }}</td><td>{{ job.city || '-' }}</td><td><span class="tag tag-info">{{ job.category || '-' }}</span></td></tr>
          <tr v-if="!cleanedJobs.length"><td colspan="4" class="empty-cell">暂无清洗后的业务数据。</td></tr>
        </tbody>
      </table>
    </section>

    <div v-if="showAddRule" class="dialog-overlay" @click.self="showAddRule = false">
      <div class="card dialog-card">
        <div class="card-header"><span class="card-title">{{ editingRule ? '编辑规则' : '新建规则' }}</span><button class="btn btn-text" @click="showAddRule = false">关闭</button></div>
        <form @submit.prevent="saveRule">
          <label class="form-group"><span class="form-label">规则名称</span><input v-model="ruleForm.name" class="form-input" required /></label>
          <div class="field-grid">
            <label><span>字段</span><select v-model="ruleForm.field" class="form-input"><option value="title">标题</option><option value="company">公司</option><option value="salary_text">薪资</option><option value="city">城市</option><option value="education">学历</option><option value="experience">经验</option></select></label>
            <label><span>方式</span><select v-model="ruleForm.rule_type" class="form-input"><option value="replace">替换</option><option value="regex">正则</option><option value="map">映射</option><option value="remove">移除</option></select></label>
          </div>
          <label v-if="ruleForm.rule_type === 'map'" class="form-group"><span class="form-label">映射 JSON</span><textarea v-model="ruleForm.mappingText" class="form-input code-input" rows="4" /></label>
          <div v-else class="field-grid">
            <label><span>匹配</span><input v-model="ruleForm.pattern" class="form-input" /></label>
            <label><span>替换为</span><input v-model="ruleForm.replacement" class="form-input" /></label>
          </div>
          <label class="form-group"><span class="form-label">说明</span><input v-model="ruleForm.description" class="form-input" /></label>
          <div class="dialog-actions"><button type="button" class="btn" @click="showAddRule = false">取消</button><button type="submit" class="btn btn-primary">保存</button></div>
        </form>
      </div>
    </div>

    <div v-if="selectedRun" class="dialog-overlay" @click.self="selectedRun = null">
      <div class="card run-dialog">
        <div class="card-header">
          <span class="card-title">清洗详情</span>
          <button class="btn btn-text" @click="selectedRun = null">关闭</button>
        </div>
        <div class="detail-summary">
          <span>{{ selectedRun.workflow_name || selectedRun.workflow_code }}</span>
          <strong>{{ resultText(selectedRun) }}</strong>
          <small>{{ formatDate(selectedRun.finished_at || selectedRun.created_at) }}</small>
        </div>
        <div class="before-after">
          <div>
            <h4>清洗前样本</h4>
            <div v-for="(item, index) in selectedInputSamples" :key="index" class="sample-row">
              <strong>{{ displayText(item.title) }}</strong>
              <p>{{ joinDisplay([item.company, item.city, item.salary_text]) }}</p>
              <small>{{ inputPreview(item) }}</small>
            </div>
            <div v-if="!selectedInputSamples.length" class="empty-cell">旧记录没有保存清洗前样本，新运行会自动记录。</div>
          </div>
          <div>
            <h4>清洗后样本</h4>
            <div v-for="(item, index) in selectedOutputSamples" :key="index" class="sample-row">
              <strong>{{ displayText(item.title) }}</strong>
              <p>{{ joinDisplay([item.company, item.city, item.category]) }}</p>
              <small>{{ joinDisplay([item.education, item.salary_display]) }}</small>
            </div>
            <div v-if="!selectedOutputSamples.length" class="empty-cell">暂无清洗后样本。</div>
          </div>
        </div>
      </div>
    </div>

    <div v-if="pipelineResult" class="dialog-overlay" @click.self="pipelineResult = null">
      <div class="card dialog-card">
        <div class="card-header"><span class="card-title">清洗完成</span><button class="btn btn-text" @click="pipelineResult = null">关闭</button></div>
        <div class="metric-line"><span>处理 {{ pipelineResult.total }}</span><span>入库 {{ pipelineResult.cleaned }}</span><span>去重 {{ pipelineResult.duplicates_skipped }}</span><span>非岗位拦截 {{ pipelineResult.rejected_non_job || 0 }}</span><span>错误 {{ pipelineResult.errors }}</span></div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import api from '../../api'

const stats = ref<any>({ total_raw: 0, pending_raw: 0, total_cleaned: 0 })
const rules = ref<any[]>([])
const cleaningTasks = ref<any[]>([])
const cleanedJobs = ref<any[]>([])
const runRecords = ref<any[]>([])
const automationStatus = ref<any>({ pending_raw: 0, running_count: 0, success_runs: 0, workflows: [] })
const plan = ref<any>(null)
const savedWorkflow = ref<any>(null)
const lastRun = ref<any>(null)
const selectedRun = ref<any>(null)
const activeTab = ref('script')
const opsTab = ref<'runs' | 'jobs'>('runs')
const activeScenario = ref('rag')
const resultTarget = ref('rag')
const planning = ref(false)
const savingWorkflow = ref(false)
const runningWorkflow = ref(false)
const planMessage = ref('')
const showAddRule = ref(false)
const showRules = ref(false)
const editingRule = ref<any>(null)
const pipelineResult = ref<any>(null)
const activeCleaningTask = ref<any>(null)

const planForm = ref({
  objective: '',
  data_type: 'unstructured',
  scale: 'large',
  modalities: ['text'],
  source_format: 'jsonl',
  input_path: 'data/raw/policies.jsonl',
  output_path: 'data/cleaned/policies_for_rag.jsonl',
  constraints: '',
})

const ruleForm = ref({ name: '', field: 'city', rule_type: 'replace', pattern: '', replacement: '', mappingText: '{}', description: '' })
const scenarios = [
  { key: 'jobs', title: '岗位数据', action: '入岗位库', desc: '岗位、薪资、城市、学历、分类。' },
  { key: 'rag', title: '知识库资料', action: '入知识库', desc: '政策、公告、网页正文。' },
  { key: 'dedup', title: '重复内容', action: '合并去重', desc: '减少重复召回和相似段落。' },
  { key: 'web', title: '大批量网页', action: '外部批处理', desc: '海量网页、多来源语料治理。' },
]
const tabs = [{ key: 'script', label: '脚本' }, { key: 'yaml', label: 'YAML' }, { key: 'toml', label: 'TOML' }]

const enabledRules = computed(() => rules.value.filter(rule => rule.enabled).length)
const cleaningWorkflows = computed(() => automationStatus.value.workflows || [])
const autoStatusText = computed(() => {
  if ((automationStatus.value.running_count || 0) > 0) return '正在运行'
  if ((automationStatus.value.pending_tasks || cleaningTasks.value.length || 0) > 0) return '有待处理任务'
  if ((automationStatus.value.pending_raw || 0) > 0) return '有待处理数据'
  return '空闲'
})
const workflowDraft = computed(() => plan.value?.workflow_draft || null)
const normalizedStages = computed(() => {
  const stages = Array.isArray(plan.value?.stages) ? plan.value.stages : []
  return (stages.length ? stages : [
    { name: '抽样检查', output: '先看样本质量。' },
    { name: '生成方案', output: '形成配置和脚本。' },
    { name: '小批试跑', output: '检查误删和去重。' },
    { name: '业务回流', output: '回流岗位库或知识库。' },
  ]).map((item: any) => ({ name: item.name || item.title || '执行步骤', output: item.output || item.description || item.owner || '' }))
})
const normalizedGates = computed(() => Array.isArray(plan.value?.quality_gates) && plan.value.quality_gates.length ? plan.value.quality_gates : ['先样本试跑', '保留来源和过滤原因', '人工确认后全量执行'])
const activeArtifact = computed(() => {
  if (!plan.value) return ''
  if (activeTab.value === 'yaml') return plan.value.yaml_config || '该方案暂无 YAML 配置。'
  if (activeTab.value === 'toml') return plan.value.toml_config || '该方案暂无 TOML 配置。'
  return plan.value.runner_script || '该方案暂无脚本。'
})
const runSummary = computed(() => lastRun.value?.admin_summary || lastRun.value?.output_payload?.result || {})
const selectedInputSamples = computed(() => selectedRun.value?.output_payload?.input_samples || selectedRun.value?.output_payload?.result?.input_samples || [])
const selectedOutputSamples = computed(() => selectedRun.value?.output_payload?.samples || selectedRun.value?.output_payload?.result?.samples || [])

async function fetchStats() { try { const res: any = await api.get('/api/v1/datacollection/cleaning/stats'); stats.value = res.data || stats.value } catch {} }
async function fetchRules() { try { const res: any = await api.get('/api/v1/datacollection/cleaning/rules'); rules.value = res.data || [] } catch {} }
async function fetchCleaningTasks() { try { const res: any = await api.get('/api/v1/datacollection/cleaning/tasks'); cleaningTasks.value = res.data || [] } catch {} }
async function fetchCleanedJobs() { try { const res: any = await api.get('/api/v1/datacollection/jobs?page_size=10'); cleanedJobs.value = res.data?.items || [] } catch {} }
async function fetchAutomationStatus() {
  try {
    const res: any = await api.get('/api/v1/datacollection/cleaning/workflow/status')
    automationStatus.value = res.data || automationStatus.value
  } catch {}
}
async function fetchWorkflowRuns() {
  try {
    const res: any = await api.get('/api/v1/datacollection/cleaning/workflow/runs?limit=10')
    runRecords.value = res.data || []
    if (runRecords.value.length) lastRun.value = runRecords.value[0]
  } catch {}
}
function refreshAll() { fetchStats(); fetchRules(); fetchCleaningTasks(); fetchCleanedJobs(); fetchWorkflowRuns(); fetchAutomationStatus() }
function chooseScenario(key: string) { activeScenario.value = key; fillScenario(key) }
function fillScenario(type: string) {
  if (type === 'jobs') {
    resultTarget.value = 'job_dwd'
    planForm.value = { ...planForm.value, objective: '把采集来的招聘岗位整理成可搜索、可推荐、可进入知识库的标准岗位数据。', data_type: 'structured', scale: 'medium', input_path: 'database:odds_collected_records', output_path: 'database:dwd_job_posts', constraints: '保留来源链接，清洗后写入岗位库并进入向量化流程。' }
  } else if (type === 'dedup') {
    resultTarget.value = 'dedup'
    planForm.value = { ...planForm.value, objective: '对知识库切片和政策文档做重复内容治理，减少重复召回。', data_type: 'unstructured', scale: 'large', input_path: 'data/knowledge/chunks.jsonl', output_path: 'data/knowledge/chunks_dedup.jsonl', constraints: '输出重复簇报告，阈值需要可调整。' }
  } else if (type === 'web') {
    resultTarget.value = 'export'
    planForm.value = { ...planForm.value, objective: '治理大批量网页抓取内容，过滤广告、导航、乱码、低质量页面和重复页面。', data_type: 'web', scale: 'very_large', input_path: 'data/raw/web/*.jsonl', output_path: 'data/cleaned/web/', constraints: '先抽样审核再全量执行，所有丢弃内容记录原因。' }
  } else {
    resultTarget.value = 'rag'
    planForm.value = { ...planForm.value, objective: '把就业政策、招聘公告、学校通知等资料整理成适合知识库检索的高质量段落。', data_type: 'unstructured', scale: 'large', input_path: 'data/raw/policies.jsonl', output_path: 'data/cleaned/policies_for_rag.jsonl', constraints: '保留标题、发布时间、来源链接，记录过滤原因。' }
  }
}
function syncTarget() {
  if (resultTarget.value === 'job_dwd') planForm.value.output_path = 'database:dwd_job_posts'
  if (resultTarget.value === 'rag') planForm.value.output_path = 'data/cleaned/for_rag.jsonl'
  if (resultTarget.value === 'dedup') planForm.value.output_path = 'data/cleaned/dedup.jsonl'
  if (resultTarget.value === 'export') planForm.value.output_path = 'data/cleaned/export.jsonl'
}
async function generatePlan() {
  if (!planForm.value.objective.trim()) return
  planning.value = true; planMessage.value = ''; savedWorkflow.value = null; lastRun.value = null
  try {
    const res: any = await api.post('/api/v1/datacollection/cleaning/plan', planForm.value)
    plan.value = res.data; activeTab.value = plan.value?.runner_script ? 'script' : 'yaml'
    planMessage.value = '已生成清洗方案草稿，可以保存为工作流后运行。'
  } catch { planMessage.value = '生成方案失败' } finally { planning.value = false }
}
async function savePlanAsWorkflow() {
  if (!plan.value) return null
  savingWorkflow.value = true
  try {
    const res: any = await api.post('/api/v1/datacollection/cleaning/workflow', { plan: plan.value, status: workflowDraft.value?.status || 'active' })
    savedWorkflow.value = res.data; planMessage.value = '清洗方案已保存为工作流。'; await fetchWorkflowRuns(); return savedWorkflow.value
  } catch { planMessage.value = '保存工作流失败'; return null } finally { savingWorkflow.value = false }
}
async function runSavedWorkflow() {
  if (!plan.value) return
  runningWorkflow.value = true
  try {
    const workflow = savedWorkflow.value || await savePlanAsWorkflow()
    if (!workflow?.code) return
    const res: any = await api.post(`/api/v1/datacollection/cleaning/workflow/${workflow.code}/run`, { query: planForm.value.objective })
    lastRun.value = res.data; selectedRun.value = res.data; planMessage.value = res.message || '清洗工作流已运行。'
    if (activeCleaningTask.value?.id && res.data?.status === 'success') {
      await closeCleaningTask(activeCleaningTask.value, 'resolved')
      activeCleaningTask.value = null
    }
    await Promise.all([fetchStats(), fetchCleaningTasks(), fetchCleanedJobs(), fetchWorkflowRuns()])
  } catch { planMessage.value = '运行工作流失败' } finally { runningWorkflow.value = false }
}
async function runPipeline() { try { const res: any = await api.post('/api/v1/datacollection/cleaning/run', {}); pipelineResult.value = res.data; refreshAll() } catch {} }
async function useCleaningTask(item: any) {
  activeCleaningTask.value = item
  activeScenario.value = item.data_type === 'job' ? 'jobs' : item.data_type === 'article' ? 'rag' : 'web'
  if (item.data_type === 'job') resultTarget.value = 'job_dwd'
  else if (item.data_type === 'unknown' || item.data_type === 'crawl') resultTarget.value = 'export'
  else resultTarget.value = 'rag'
  planForm.value = {
    ...planForm.value,
    objective: `${item.title}：${item.reason}`,
    data_type: item.data_type || 'unknown',
    input_path: item.task_id ? `collection_task:${item.task_id}` : 'database:ods_collected_records',
    output_path: resultTarget.value === 'job_dwd' ? 'database:dwd_job_posts' : resultTarget.value === 'rag' ? 'data/cleaned/for_rag.jsonl' : 'data/cleaned/export.jsonl',
    constraints: '先基于任务样本生成清洗策略；保留来源、过滤原因和质量门禁结果；确认后沉淀为可复用工作流。',
  }
  planMessage.value = `任务 #${item.id} 已交给清洗 Agent，正在生成策略草稿。`
  try { await api.put(`/api/v1/datacollection/cleaning/tasks/${item.id}`, { status: 'planning' }) } catch {}
  await generatePlan()
  await fetchCleaningTasks()
}
async function closeCleaningTask(item: any, status = 'ignored') {
  try {
    await api.put(`/api/v1/datacollection/cleaning/tasks/${item.id}`, { status })
    await fetchCleaningTasks()
  } catch {}
}
function taskTypeText(type: string) {
  return ({ job: '岗位清洗', article: '资讯/知识库', unknown: '未知数据', crawl: '采集异常' } as any)[type] || type || '未知数据'
}
function resetRuleForm() { ruleForm.value = { name: '', field: 'city', rule_type: 'replace', pattern: '', replacement: '', mappingText: '{}', description: '' } }
function openRuleDialog() { editingRule.value = null; resetRuleForm(); showAddRule.value = true }
function editRule(rule: any) { editingRule.value = rule; ruleForm.value = { name: rule.name, field: rule.field, rule_type: rule.rule_type, pattern: rule.pattern || '', replacement: rule.replacement || '', mappingText: JSON.stringify(rule.mapping || {}, null, 2), description: rule.description || '' }; showAddRule.value = true }
async function saveRule() {
  const body: any = { name: ruleForm.value.name, field: ruleForm.value.field, rule_type: ruleForm.value.rule_type, pattern: ruleForm.value.pattern, replacement: ruleForm.value.replacement, description: ruleForm.value.description, enabled: true }
  if (ruleForm.value.rule_type === 'map') { try { body.mapping = JSON.parse(ruleForm.value.mappingText || '{}') } catch { body.mapping = {} } }
  try { if (editingRule.value) await api.put(`/api/v1/datacollection/cleaning/rules/${editingRule.value.id}`, body); else await api.post('/api/v1/datacollection/cleaning/rules', body); showAddRule.value = false; fetchRules() } catch {}
}
async function toggleRule(rule: any) { try { await api.put(`/api/v1/datacollection/cleaning/rules/${rule.id}`, { enabled: !rule.enabled }); fetchRules() } catch {} }
function openRunDetail(item: any) { selectedRun.value = item }
function copyActiveArtifact() { navigator.clipboard?.writeText(activeArtifact.value); planMessage.value = '已复制当前配置。' }
function businessToolkitName(id: string) { return ({ internal_job_pipeline: '内置岗位清洗', data_juicer: 'Data-Juicer', dolma: 'Dolma', text_dedup: 'TextDedup / SemHash' } as any)[id] || id || '智能清洗' }
function executionModeText(mode: string) { return mode === 'internal' ? '系统内执行' : mode === 'external_handoff' ? '外部交付' : mode || '未记录' }
function statusText(status: string) { return ({ success: '成功', failed: '失败', running: '运行中', pending: '等待中' } as any)[status] || status || '未知' }
function resultText(item: any) { const summary = item.admin_summary || {}; return summary.execution_mode === 'external_handoff' ? '已生成外部执行配置' : `处理 ${summary.total || 0}，入库 ${summary.cleaned || 0}` }
function fieldLabel(field: string) { return ({ title: '标题', company: '公司', salary_text: '薪资', city: '城市', education: '学历', experience: '经验' } as any)[field] || field }
function ruleTypeLabel(type: string) { return ({ replace: '替换', regex: '正则', map: '映射', remove: '移除' } as any)[type] || type }
function formatDate(value: string) { return value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '-' }
function cleanText(value: any) {
  const text = String(value || '').trim()
  if (!text) return ''
  const questionMarks = (text.match(/\?/g) || []).length
  const replacementMarks = (text.match(/�/g) || []).length
  const brokenRatio = (questionMarks + replacementMarks) / Math.max(text.length, 1)
  if ((questionMarks >= 4 && brokenRatio > 0.12) || replacementMarks >= 2) return ''
  return text
}
function displayText(value: any, fallback = '-') {
  const text = cleanText(value)
  if (!text) return fallback || '-'
  return text
}
function joinDisplay(values: any[]) {
  const parts = values.map(cleanText).filter(Boolean)
  return parts.length ? parts.join(' · ') : '字段未提取'
}
function inputPreview(item: any) {
  const raw = cleanText(item.raw_preview)
  if (!raw) return cleanText(item.source_url) || '原始摘要未记录'
  try {
    const parsed = JSON.parse(raw)
    return joinDisplay([parsed.experience, parsed.education, parsed.source_url || item.source_url])
  } catch {
    return raw.length > 90 ? `${raw.slice(0, 90)}...` : raw
  }
}
onMounted(() => { fillScenario(activeScenario.value); refreshAll() })
</script>

<style scoped>
.page-head { display: flex; justify-content: space-between; gap: 18px; align-items: flex-start; margin-bottom: 16px; }
.page-subtitle, .muted { color: var(--text-tertiary); font-size: 13px; }
.head-actions, .dialog-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.status-rail { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); border: 1px solid var(--border-light); margin-bottom: 16px; }
.status-rail > div { padding: 12px 16px; border-right: 1px solid var(--border-light); }
.status-rail > div:last-child { border-right: none; }
.status-rail span, .status-rail small, .compact-table small, .sample-row small { display: block; color: var(--text-tertiary); font-size: 12px; }
.status-rail strong { display: block; margin: 4px 0 0; font-size: 22px; }
.automation-strip { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin: -6px 0 16px; padding: 9px 12px; border: 1px solid var(--border-light); background: var(--bg-secondary); color: var(--text-secondary); font-size: 12px; }
.automation-strip span { border-right: 1px solid var(--border-light); padding-right: 10px; }
.automation-strip span:last-child { border-right: none; padding-right: 0; }
.automation-strip strong { margin-right: 6px; color: var(--text-primary); }
.workbench { display: grid; grid-template-columns: 0.85fr 1.15fr; gap: 16px; align-items: stretch; }
.task-card, .plan-card { height: 100%; display: flex; flex-direction: column; }
.plan-card .empty-state { flex: 1; }
.compact-header { margin-bottom: 14px; padding-bottom: 12px; }
.scenario-list { display: grid; gap: 8px; margin-bottom: 14px; }
.cleaning-task-list { display: grid; gap: 8px; margin-bottom: 14px; }
.cleaning-task-item { display: grid; grid-template-columns: 1fr auto; gap: 10px; align-items: center; border: 1px solid var(--border-light); background: var(--bg-primary); padding: 10px 12px; }
.cleaning-task-item.high { border-left: 3px solid var(--danger); }
.cleaning-task-item strong { display: block; font-size: 14px; }
.cleaning-task-item small { display: block; margin-top: 4px; color: var(--text-tertiary); font-size: 12px; line-height: 1.45; }
.task-actions { display: flex; gap: 6px; white-space: nowrap; }
.scenario-row { display: grid; grid-template-columns: 1fr auto; gap: 10px; align-items: center; width: 100%; text-align: left; border: 1px solid var(--border-light); background: var(--bg-primary); padding: 10px 12px; cursor: pointer; }
.scenario-row.active { border-color: var(--accent-sage); background: rgba(123, 141, 110, 0.08); }
.scenario-row small { display: block; color: var(--text-tertiary); font-size: 12px; line-height: 1.45; }
.scenario-row em { color: var(--text-secondary); font-size: 12px; font-style: normal; }
.field-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.field-grid label span { display: block; margin-bottom: 6px; color: var(--text-secondary); font-size: 13px; }
.full-btn { width: 100%; margin-top: 12px; }
.inline-message, .rules-inline, .last-run { margin-top: 10px; padding: 10px 12px; border: 1px solid var(--border-light); background: var(--bg-secondary); }
.rules-inline, .workflow-line { display: flex; justify-content: space-between; gap: 12px; align-items: center; }
.rules-inline p { margin: 2px 0 0; font-size: 12px; }
.rule-panel { margin-top: 10px; border: 1px solid var(--border-light); padding: 10px; max-height: 250px; overflow: auto; }
.rule-toolbar { display: flex; justify-content: space-between; gap: 10px; align-items: center; margin-bottom: 8px; }
.workflow-chip-list { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
.workflow-chip-list span { border: 1px solid var(--border-light); background: var(--bg-secondary); padding: 4px 7px; color: var(--text-secondary); font-size: 12px; }
.rule-list { display: grid; gap: 6px; }
.rule-item { display: flex; justify-content: space-between; gap: 8px; padding: 8px; border-bottom: 1px solid var(--border-light); }
.rule-item.disabled { opacity: 0.55; }
.rule-item small { display: block; color: var(--text-tertiary); font-size: 12px; }
.empty-state { min-height: 220px; display: grid; place-content: center; text-align: center; background: var(--bg-secondary); border: 1px dashed var(--border-light); padding: 20px; }
.plan-summary { display: grid; grid-template-columns: auto 1fr; gap: 12px; align-items: start; }
.plan-summary p { margin: 4px 0 0; font-size: 12px; line-height: 1.6; }
.status-pill, .toolkit-pill { border: 1px solid var(--border-light); padding: 4px 9px; font-size: 12px; color: var(--text-secondary); }
.status-pill.ready, .toolkit-pill { border-color: var(--accent-sage); color: var(--accent-sage); }
.step-strip { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin: 14px 0; }
.step-strip span { border: 1px solid var(--border-light); padding: 9px; font-size: 12px; }
.step-strip em { display: block; color: var(--accent-sage); font-style: normal; }
.workflow-line { border: 1px solid var(--border-light); padding: 12px; }
.workflow-line small { display: block; color: var(--text-tertiary); font-size: 12px; margin-top: 2px; }
.metric-line { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin-top: 8px; }
.metric-line span { border: 1px solid var(--border-light); padding: 7px 8px; font-size: 12px; background: var(--bg-primary); }
.advanced-details { margin-top: 12px; border-top: 1px solid var(--border-light); padding-top: 10px; }
.advanced-details summary { cursor: pointer; color: var(--text-secondary); font-size: 13px; }
.check-list, .tabs { display: flex; gap: 6px; flex-wrap: wrap; margin: 10px 0; }
.check-list span, .tab-btn { border: 1px solid var(--border-light); background: var(--bg-primary); color: var(--text-secondary); padding: 5px 9px; font-size: 12px; cursor: pointer; }
.tab-btn.active { border-color: var(--accent-sage); color: var(--text-primary); }
.artifact { max-height: 220px; overflow: auto; background: #111827; color: #e5e7eb; padding: 12px; font-size: 12px; line-height: 1.6; }
.ops-card { margin-top: 16px; }
.flat-tabs { margin: 0; }
.compact-table td, .compact-table th { padding: 10px 12px; }
.dialog-overlay { position: fixed; inset: 0; z-index: 100; background: rgba(17, 24, 39, 0.36); display: flex; align-items: center; justify-content: center; padding: 24px; }
.dialog-card { width: min(680px, 100%); max-height: 86vh; overflow: auto; }
.run-dialog { width: min(980px, 100%); max-height: 86vh; overflow: auto; }
.detail-summary { display: grid; grid-template-columns: 1fr auto auto; gap: 12px; align-items: center; margin-bottom: 14px; }
.before-after { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.sample-row { border: 1px solid var(--border-light); padding: 10px; margin-bottom: 8px; background: var(--bg-secondary); }
.sample-row p { margin: 3px 0; font-size: 12px; line-height: 1.5; }
.code-input { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
.btn-xs { font-size: 12px; padding: 2px 6px; }
@media (max-width: 1100px) { .workbench, .before-after { grid-template-columns: 1fr; } }
@media (max-width: 760px) {
  .page-head, .rules-inline, .workflow-line, .detail-summary { flex-direction: column; display: flex; align-items: stretch; }
  .status-rail, .field-grid, .step-strip, .metric-line { grid-template-columns: 1fr; }
  .status-rail > div { border-right: none; border-bottom: 1px solid var(--border-light); }
}
</style>
