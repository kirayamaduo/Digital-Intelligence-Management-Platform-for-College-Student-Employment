<template>
  <div class="cleaning-page page-container">
    <div class="page-head">
      <div>
        <h2 class="section-title">数据清洗工作台</h2>
        <p class="page-subtitle">结构化岗位数据走内置 ODS→DWD 管道；海量非结构化和多模态数据由清洗 Agent 生成可执行配置与脚本。</p>
      </div>
      <div class="head-actions">
        <button class="btn" @click="refreshAll">刷新</button>
        <button class="btn btn-primary" @click="runPipeline">运行内置岗位管道</button>
      </div>
    </div>

    <div class="stat-grid">
      <div class="card stat-card">
        <div class="stat-value">{{ stats.total_raw }}</div>
        <div class="stat-label">原始记录 ODS</div>
        <div class="stat-desc">待处理 {{ stats.pending_raw || 0 }}</div>
      </div>
      <div class="card stat-card">
        <div class="stat-value">{{ stats.total_cleaned }}</div>
        <div class="stat-label">清洗后 DWD</div>
        <div class="stat-desc">{{ stats.cities?.length || 0 }} 个城市</div>
      </div>
      <div class="card stat-card">
        <div class="stat-value">{{ enabledRules }}/{{ rules.length }}</div>
        <div class="stat-label">启用规则</div>
        <div class="stat-desc">结构化字段标准化</div>
      </div>
      <div class="card stat-card">
        <div class="stat-value">{{ installedToolCount }}</div>
        <div class="stat-label">外部框架可用</div>
        <div class="stat-desc">Data-Juicer / Dolma / TextDedup</div>
      </div>
    </div>

    <div class="toolkit-grid">
      <div v-for="tool in toolkits" :key="tool.id" class="toolkit-card" :class="{ active: plan?.recommended_toolkit === tool.id }">
        <div class="toolkit-title">
          <strong>{{ tool.name }}</strong>
          <span class="tag" :class="toolStatusClass(tool)">{{ toolStatusText(tool) }}</span>
        </div>
        <p>{{ tool.best_for }}</p>
        <div class="toolkit-meta">
          <span>{{ tool.scale }}</span>
          <span>{{ tool.modalities?.join(' / ') }}</span>
        </div>
      </div>
    </div>

    <div class="workspace-grid">
      <section class="card builder-card">
        <div class="card-header">
          <span class="card-title">清洗 Agent 方案生成</span>
        </div>
        <div class="form-group">
          <label class="form-label">业务目标</label>
          <textarea v-model="planForm.objective" class="form-input" rows="4"
            placeholder="例如：清洗网页抓取的就业政策文本，过滤噪声、去重、识别中文、保留可进入 RAG 的高质量段落。"></textarea>
        </div>
        <div class="form-grid">
          <div class="form-group">
            <label class="form-label">数据类型</label>
            <select v-model="planForm.data_type" class="form-input">
              <option value="auto">自动判断</option>
              <option value="structured">结构化岗位数据</option>
              <option value="unstructured">非结构化文本</option>
              <option value="web">网页语料</option>
              <option value="multimodal">多模态数据</option>
            </select>
          </div>
          <div class="form-group">
            <label class="form-label">规模</label>
            <select v-model="planForm.scale" class="form-input">
              <option value="small">小批量</option>
              <option value="medium">中等规模</option>
              <option value="large">大规模</option>
              <option value="very_large">TB 级以上</option>
            </select>
          </div>
        </div>
        <div class="form-grid">
          <div class="form-group">
            <label class="form-label">输入路径</label>
            <input v-model="planForm.input_path" class="form-input" />
          </div>
          <div class="form-group">
            <label class="form-label">输出路径</label>
            <input v-model="planForm.output_path" class="form-input" />
          </div>
        </div>
        <div class="form-group">
          <label class="form-label">约束</label>
          <input v-model="planForm.constraints" class="form-input" placeholder="例如：保留中文、不要丢政策时间、需要记录过滤原因、产物导入知识库" />
        </div>
        <div class="quick-row">
          <button class="btn btn-sm" @click="fillScenario('jobs')">岗位 ODS</button>
          <button class="btn btn-sm" @click="fillScenario('rag')">RAG 文档</button>
          <button class="btn btn-sm" @click="fillScenario('web')">网页语料</button>
          <button class="btn btn-sm" @click="fillScenario('dedup')">专项去重</button>
        </div>
        <button class="btn btn-primary generate-btn" :disabled="planning || !planForm.objective.trim()" @click="generatePlan">
          {{ planning ? '生成中...' : '生成清洗方案、配置与脚本' }}
        </button>
        <div v-if="planMessage" class="message">{{ planMessage }}</div>
      </section>

      <section class="card result-card">
        <div class="card-header">
          <span class="card-title">方案草稿</span>
          <button v-if="plan" class="btn btn-sm" @click="copyActiveArtifact">复制当前内容</button>
        </div>
        <div v-if="!plan" class="empty-panel">
          先描述业务目标，清洗 Agent 会给出推荐框架、执行阶段、质量门禁和脚本草稿。
        </div>
        <template v-else>
          <div class="plan-summary">
            <span class="tag tag-info">{{ toolkitName(plan.recommended_toolkit) }}</span>
            <strong>{{ plan.title }}</strong>
            <p>{{ plan.summary }}</p>
          </div>
          <div class="tabs">
            <button v-for="tab in tabs" :key="tab.key" class="tab-btn" :class="{ active: activeTab === tab.key }" @click="activeTab = tab.key">
              {{ tab.label }}
            </button>
          </div>
          <div v-if="activeTab === 'stages'" class="stage-list">
            <div v-for="(stage, index) in plan.stages || []" :key="index" class="stage-item">
              <span>{{ index + 1 }}</span>
              <div>
                <strong>{{ stage.name }}</strong>
                <p>{{ stage.output || stage.description }}</p>
              </div>
            </div>
            <div class="quality-box">
              <strong>质量门禁</strong>
              <ul>
                <li v-for="gate in plan.quality_gates || []" :key="gate">{{ gate }}</li>
              </ul>
            </div>
          </div>
          <pre v-else class="artifact"><code>{{ activeArtifact }}</code></pre>
        </template>
      </section>
    </div>

    <div class="lower-grid">
      <section class="card">
        <div class="card-header">
          <span class="card-title">结构化规则</span>
          <button class="btn btn-sm btn-primary" @click="openRuleDialog">+ 新建规则</button>
        </div>
        <div class="rule-list">
          <div v-for="rule in rules" :key="rule.id" class="rule-item" :class="{ disabled: !rule.enabled }">
            <div>
              <div class="rule-title">
                <span class="tag">{{ rule.field }}</span>
                <span class="tag tag-info">{{ rule.rule_type }}</span>
                <strong>{{ rule.name }}</strong>
              </div>
              <p>{{ rule.description || rule.pattern || mappingPreview(rule.mapping) || '未填写说明' }}</p>
            </div>
            <div class="rule-actions">
              <button class="btn btn-text btn-xs" @click="toggleRule(rule)">{{ rule.enabled ? '禁用' : '启用' }}</button>
              <button class="btn btn-text btn-xs" @click="editRule(rule)">编辑</button>
              <button class="btn btn-text btn-xs danger" @click="deleteRule(rule)">删除</button>
            </div>
          </div>
          <div v-if="!rules.length" class="empty-panel small">暂无规则。结构化岗位数据可先用内置管道，再按异常样本补规则。</div>
        </div>
      </section>

      <section class="card">
        <div class="card-header">
          <span class="card-title">清洗数据预览</span>
          <button class="btn btn-sm" @click="fetchCleanedJobs">刷新</button>
        </div>
        <table class="data-table">
          <thead>
            <tr><th>标题</th><th>公司</th><th>薪资</th><th>城市</th><th>分类</th></tr>
          </thead>
          <tbody>
            <tr v-for="job in cleanedJobs" :key="job.id">
              <td>{{ job.title }}</td>
              <td>{{ job.company || '-' }}</td>
              <td><span class="tag tag-success">{{ job.salary_display || salaryText(job) }}</span></td>
              <td>{{ job.city }}</td>
              <td><span class="tag tag-info">{{ job.category }}</span></td>
            </tr>
            <tr v-if="!cleanedJobs.length">
              <td colspan="5" class="empty-cell">暂无 DWD 数据。可先运行采集或内置岗位管道。</td>
            </tr>
          </tbody>
        </table>
      </section>
    </div>

    <div v-if="showAddRule" class="dialog-overlay" @click.self="showAddRule = false">
      <div class="card dialog-card">
        <div class="card-header">
          <span class="card-title">{{ editingRule ? '编辑规则' : '新建清洗规则' }}</span>
          <button class="btn btn-text" @click="showAddRule = false">关闭</button>
        </div>
        <form @submit.prevent="saveRule">
          <div class="form-group">
            <label class="form-label">规则名称</label>
            <input v-model="ruleForm.name" class="form-input" required placeholder="例如：成都城市标准化" />
          </div>
          <div class="form-grid">
            <div class="form-group">
              <label class="form-label">作用字段</label>
              <select v-model="ruleForm.field" class="form-input">
                <option value="title">标题</option>
                <option value="company">公司</option>
                <option value="salary_text">薪资</option>
                <option value="city">城市</option>
                <option value="education">学历</option>
                <option value="experience">经验</option>
              </select>
            </div>
            <div class="form-group">
              <label class="form-label">规则类型</label>
              <select v-model="ruleForm.rule_type" class="form-input">
                <option value="replace">替换</option>
                <option value="regex">正则</option>
                <option value="map">映射表</option>
                <option value="remove">移除</option>
              </select>
            </div>
          </div>
          <div v-if="ruleForm.rule_type === 'map'" class="form-group">
            <label class="form-label">映射表 JSON</label>
            <textarea v-model="ruleForm.mappingText" class="form-input code-input" rows="4"
              placeholder='{"成都市":"成都","四川成都":"成都"}'></textarea>
          </div>
          <div v-else class="form-grid">
            <div class="form-group">
              <label class="form-label">匹配模式</label>
              <input v-model="ruleForm.pattern" class="form-input" placeholder="例如：成都市|四川成都" />
            </div>
            <div class="form-group">
              <label class="form-label">替换为</label>
              <input v-model="ruleForm.replacement" class="form-input" placeholder="例如：成都" />
            </div>
          </div>
          <div class="form-group">
            <label class="form-label">说明</label>
            <input v-model="ruleForm.description" class="form-input" placeholder="规则作用说明..." />
          </div>
          <div class="dialog-actions">
            <button type="button" class="btn" @click="showAddRule = false">取消</button>
            <button type="submit" class="btn btn-primary">{{ editingRule ? '保存' : '创建' }}</button>
          </div>
        </form>
      </div>
    </div>

    <div v-if="pipelineResult" class="dialog-overlay" @click.self="pipelineResult = null">
      <div class="card result-dialog">
        <div class="card-header">
          <span class="card-title">内置管道运行结果</span>
          <button class="btn btn-text" @click="pipelineResult = null">关闭</button>
        </div>
        <div class="result-stats">
          <div><strong>{{ pipelineResult.total }}</strong><span>处理</span></div>
          <div><strong>{{ pipelineResult.cleaned }}</strong><span>入库</span></div>
          <div><strong>{{ pipelineResult.duplicates_skipped }}</strong><span>去重</span></div>
          <div><strong>{{ pipelineResult.errors }}</strong><span>错误</span></div>
        </div>
        <button class="btn btn-primary full-btn" @click="pipelineResult = null">确认</button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import api from '../../api'

const stats = ref<any>({ total_raw: 0, pending_raw: 0, total_cleaned: 0, cities: [], categories: [] })
const rules = ref<any[]>([])
const cleanedJobs = ref<any[]>([])
const toolkits = ref<any[]>([])
const environment = ref<Record<string, boolean>>({})
const plan = ref<any>(null)
const activeTab = ref('stages')
const planning = ref(false)
const planMessage = ref('')
const showAddRule = ref(false)
const editingRule = ref<any>(null)
const pipelineResult = ref<any>(null)

const planForm = ref({
  objective: '',
  data_type: 'auto',
  scale: 'medium',
  modalities: ['text'],
  source_format: 'jsonl',
  input_path: 'data/raw/input.jsonl',
  output_path: 'data/cleaned/output.jsonl',
  constraints: '',
})

const ruleForm = ref({
  name: '',
  field: 'city',
  rule_type: 'replace',
  pattern: '',
  replacement: '',
  mappingText: '{}',
  description: '',
})

const tabs = [
  { key: 'stages', label: '阶段' },
  { key: 'yaml', label: 'YAML' },
  { key: 'toml', label: 'TOML' },
  { key: 'script', label: '脚本' },
]

const enabledRules = computed(() => rules.value.filter(r => r.enabled).length)
const installedToolCount = computed(() => Object.values(environment.value).filter(Boolean).length)
const activeArtifact = computed(() => {
  if (!plan.value) return ''
  if (activeTab.value === 'yaml') return plan.value.yaml_config || '当前方案不需要 YAML 配置。'
  if (activeTab.value === 'toml') return plan.value.toml_config || '当前方案不需要 TOML 配置。'
  if (activeTab.value === 'script') return plan.value.runner_script || '当前方案暂无脚本。'
  return JSON.stringify(plan.value.stages || [], null, 2)
})

async function fetchStats() {
  try {
    const res: any = await api.get('/api/v1/datacollection/cleaning/stats')
    stats.value = res.data || stats.value
  } catch {}
}

async function fetchRules() {
  try {
    const res: any = await api.get('/api/v1/datacollection/cleaning/rules')
    rules.value = res.data || []
  } catch {}
}

async function fetchCleanedJobs() {
  try {
    const res: any = await api.get('/api/v1/datacollection/jobs?page_size=12')
    cleanedJobs.value = res.data?.items || []
  } catch {}
}

async function fetchToolkits() {
  try {
    const res: any = await api.get('/api/v1/datacollection/cleaning/toolkits')
    toolkits.value = res.data?.toolkits || []
    environment.value = res.data?.environment || {}
  } catch {}
}

function refreshAll() {
  fetchStats()
  fetchRules()
  fetchCleanedJobs()
  fetchToolkits()
}

function fillScenario(type: string) {
  if (type === 'jobs') {
    planForm.value = {
      ...planForm.value,
      objective: '清洗结构化招聘岗位 ODS 数据，标准化薪资、城市、学历和岗位分类，去重后写入 DWD 并进入岗位知识库。',
      data_type: 'structured',
      scale: 'medium',
      input_path: 'database:odds_collected_records',
      output_path: 'database:dwd_job_posts',
      constraints: '必须保留 source_url，清洗后自动进入向量库和 RAG。',
    }
  } else if (type === 'rag') {
    planForm.value = {
      ...planForm.value,
      objective: '清洗就业政策、招聘公告、学校通知等非结构化文本，过滤导航噪声、重复段落和低质量内容，产物进入 RAG 知识库。',
      data_type: 'unstructured',
      scale: 'large',
      input_path: 'data/raw/policies.jsonl',
      output_path: 'data/cleaned/policies_for_rag.jsonl',
      constraints: '保留标题、发布时间、来源链接，记录过滤原因。',
    }
  } else if (type === 'web') {
    planForm.value = {
      ...planForm.value,
      objective: '处理网页抓取的大规模中文语料，做语言识别、广告噪声过滤、质量评分、近重复去重和安全过滤。',
      data_type: 'web',
      scale: 'very_large',
      input_path: 's3://careerplan/raw-web/*.jsonl',
      output_path: 's3://careerplan/clean-web/',
      constraints: '可分布式执行，先小样本验收，再全量运行。',
    }
  } else {
    planForm.value = {
      ...planForm.value,
      objective: '对已有文本知识库做精确去重、近重复去重和语义聚类去重，减少 RAG 重复召回。',
      data_type: 'unstructured',
      scale: 'large',
      input_path: 'data/knowledge/chunks.jsonl',
      output_path: 'data/knowledge/chunks_dedup.jsonl',
      constraints: '不要误删政策条款，阈值需要可调并输出重复簇报告。',
    }
  }
}

async function generatePlan() {
  if (!planForm.value.objective.trim()) return
  planning.value = true
  planMessage.value = ''
  try {
    const res: any = await api.post('/api/v1/datacollection/cleaning/plan', planForm.value)
    plan.value = res.data
    activeTab.value = 'stages'
    planMessage.value = res.message || '已生成方案草稿'
  } catch {
    planMessage.value = '生成方案失败'
  } finally {
    planning.value = false
  }
}

async function runPipeline() {
  try {
    const res: any = await api.post('/api/v1/datacollection/cleaning/run', {})
    pipelineResult.value = res.data
    refreshAll()
  } catch {}
}

function resetRuleForm() {
  ruleForm.value = { name: '', field: 'city', rule_type: 'replace', pattern: '', replacement: '', mappingText: '{}', description: '' }
}

function openRuleDialog() {
  editingRule.value = null
  resetRuleForm()
  showAddRule.value = true
}

function editRule(rule: any) {
  editingRule.value = rule
  ruleForm.value = {
    name: rule.name,
    field: rule.field,
    rule_type: rule.rule_type,
    pattern: rule.pattern || '',
    replacement: rule.replacement || '',
    mappingText: JSON.stringify(rule.mapping || {}, null, 2),
    description: rule.description || '',
  }
  showAddRule.value = true
}

async function saveRule() {
  const body: any = {
    name: ruleForm.value.name,
    field: ruleForm.value.field,
    rule_type: ruleForm.value.rule_type,
    description: ruleForm.value.description,
  }
  if (ruleForm.value.rule_type === 'map') {
    try { body.mapping = JSON.parse(ruleForm.value.mappingText) } catch { body.mapping = {} }
  } else {
    body.pattern = ruleForm.value.pattern
    body.replacement = ruleForm.value.replacement
  }
  try {
    if (editingRule.value) await api.put(`/api/v1/datacollection/cleaning/rules/${editingRule.value.id}`, body)
    else await api.post('/api/v1/datacollection/cleaning/rules', body)
    showAddRule.value = false
    editingRule.value = null
    resetRuleForm()
    fetchRules()
  } catch {}
}

async function toggleRule(rule: any) {
  try {
    await api.put(`/api/v1/datacollection/cleaning/rules/${rule.id}`, { enabled: !rule.enabled })
    rule.enabled = !rule.enabled
  } catch {}
}

async function deleteRule(rule: any) {
  if (!confirm(`确定删除规则「${rule.name}」？`)) return
  try {
    await api.delete(`/api/v1/datacollection/cleaning/rules/${rule.id}`)
    rules.value = rules.value.filter(r => r.id !== rule.id)
  } catch {}
}

function toolkitName(id: string) {
  return toolkits.value.find(t => t.id === id)?.name || id || '未选择'
}

function toolStatusText(tool: any) {
  if (tool.status === 'ready') return '内置可用'
  return environment.value[tool.id] ? '已安装' : '外部框架'
}

function toolStatusClass(tool: any) {
  if (tool.status === 'ready' || environment.value[tool.id]) return 'tag-success'
  return 'tag-warning'
}

function mappingPreview(mapping: any) {
  if (!mapping || typeof mapping !== 'object') return ''
  return Object.keys(mapping).slice(0, 3).join(', ')
}

function salaryText(job: any) {
  if (job.salary_min && job.salary_max) return `${job.salary_min}-${job.salary_max}K`
  if (job.salary_min) return `${job.salary_min}K起`
  if (job.salary_max) return `至${job.salary_max}K`
  return '面议'
}

async function copyActiveArtifact() {
  try {
    await navigator.clipboard.writeText(activeArtifact.value)
    planMessage.value = '已复制当前内容'
  } catch {
    planMessage.value = '复制失败，可手动选择内容'
  }
}

onMounted(() => {
  refreshAll()
  fillScenario('rag')
})
</script>

<style scoped>
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  margin-bottom: 16px;
}
.page-subtitle {
  margin: -4px 0 0;
  color: var(--text-tertiary);
  font-size: 13px;
}
.head-actions, .quick-row, .dialog-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.stat-desc {
  font-size: 12px;
  color: var(--text-tertiary);
  margin-top: 2px;
}
.toolkit-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin: 16px 0;
}
.toolkit-card {
  border: 1px solid var(--border-light);
  background: var(--bg-primary);
  padding: 12px;
}
.toolkit-card.active {
  border-color: var(--accent-sage);
  box-shadow: inset 0 0 0 1px var(--accent-sage);
}
.toolkit-title {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  align-items: center;
}
.toolkit-card p {
  margin: 8px 0;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.5;
}
.toolkit-meta {
  display: flex;
  flex-direction: column;
  gap: 2px;
  color: var(--text-tertiary);
  font-size: 12px;
}
.workspace-grid, .lower-grid {
  display: grid;
  grid-template-columns: minmax(360px, 0.9fr) minmax(520px, 1.1fr);
  gap: 20px;
  align-items: start;
}
.lower-grid { margin-top: 20px; }
.form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.generate-btn, .full-btn {
  width: 100%;
  margin-top: 12px;
}
.message {
  margin-top: 10px;
  padding: 8px 10px;
  border: 1px solid var(--border-light);
  background: var(--bg-secondary);
  color: var(--text-secondary);
  font-size: 12px;
}
.empty-panel {
  padding: 48px 16px;
  text-align: center;
  color: var(--text-tertiary);
  font-size: 14px;
}
.empty-panel.small { padding: 24px 12px; }
.plan-summary {
  padding: 10px 0 12px;
  border-bottom: 1px solid var(--border-light);
}
.plan-summary strong {
  display: block;
  margin-top: 8px;
}
.plan-summary p {
  margin: 6px 0 0;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.6;
}
.tabs {
  display: flex;
  gap: 6px;
  margin: 12px 0;
}
.tab-btn {
  border: 1px solid var(--border-light);
  background: var(--bg-primary);
  color: var(--text-secondary);
  padding: 5px 10px;
  cursor: pointer;
  font-size: 12px;
}
.tab-btn.active {
  border-color: var(--accent-sage);
  color: var(--text-primary);
}
.stage-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.stage-item {
  display: grid;
  grid-template-columns: 28px 1fr;
  gap: 10px;
  align-items: start;
}
.stage-item > span {
  width: 24px;
  height: 24px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: var(--bg-secondary);
  border: 1px solid var(--border-light);
  font-size: 12px;
}
.stage-item p {
  margin: 3px 0 0;
  color: var(--text-tertiary);
  font-size: 12px;
}
.quality-box {
  margin-top: 4px;
  padding: 10px 12px;
  background: var(--bg-secondary);
  border: 1px solid var(--border-light);
}
.quality-box ul {
  margin: 8px 0 0 18px;
  padding: 0;
  color: var(--text-secondary);
  font-size: 12px;
  line-height: 1.7;
}
.artifact {
  min-height: 360px;
  max-height: 520px;
  overflow: auto;
  background: #111827;
  color: #e5e7eb;
  padding: 14px;
  font-size: 12px;
  line-height: 1.6;
}
.rule-list {
  max-height: 420px;
  overflow-y: auto;
}
.rule-item {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 0;
  border-bottom: 1px solid var(--border-light);
}
.rule-item.disabled { opacity: 0.55; }
.rule-title {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.rule-item p {
  margin: 4px 0 0;
  color: var(--text-tertiary);
  font-size: 12px;
}
.rule-actions {
  display: flex;
  gap: 4px;
  white-space: nowrap;
}
.btn-xs {
  font-size: 11px;
  padding: 2px 6px;
}
.danger { color: var(--danger); }
.empty-cell {
  text-align: center;
  padding: 40px;
  color: var(--text-tertiary);
}
.dialog-card, .result-dialog {
  width: min(560px, calc(100vw - 32px));
  margin: auto;
  position: relative;
  top: 50%;
  transform: translateY(-50%);
}
.code-input, .artifact {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
.result-stats {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px;
  text-align: center;
}
.result-stats div {
  background: var(--bg-secondary);
  border: 1px solid var(--border-light);
  padding: 14px 8px;
}
.result-stats strong {
  display: block;
  font-size: 22px;
}
.result-stats span {
  color: var(--text-tertiary);
  font-size: 12px;
}
@media (max-width: 1180px) {
  .toolkit-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .workspace-grid, .lower-grid { grid-template-columns: 1fr; }
}
@media (max-width: 720px) {
  .page-head { flex-direction: column; }
  .toolkit-grid, .form-grid { grid-template-columns: 1fr; }
}
</style>
