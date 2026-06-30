<template>
  <div class="cleaning-page page-container">
    <div class="page-head">
      <div>
        <h2 class="section-title">数据清洗</h2>
        <p class="page-subtitle">从业务目标出发生成清洗方案。技术配置和脚本保留在高级信息里，日常使用只需要选择场景、确认方案、执行或交付。</p>
      </div>
      <div class="head-actions">
        <button class="btn" @click="refreshAll">刷新状态</button>
        <button class="btn btn-primary" @click="runPipeline">清洗岗位数据</button>
      </div>
    </div>

    <div class="health-strip">
      <div>
        <span class="health-label">待清洗原始数据</span>
        <strong>{{ stats.pending_raw || 0 }}</strong>
        <small>共 {{ stats.total_raw || 0 }} 条</small>
      </div>
      <div>
        <span class="health-label">已整理入库</span>
        <strong>{{ stats.total_cleaned || 0 }}</strong>
        <small>岗位、知识库可继续消费</small>
      </div>
      <div>
        <span class="health-label">清洗规则</span>
        <strong>{{ enabledRules }}/{{ rules.length }}</strong>
        <small>用于字段标准化</small>
      </div>
      <div>
        <span class="health-label">外部清洗能力</span>
        <strong>{{ externalReadyText }}</strong>
        <small>只在大规模任务时启用</small>
      </div>
    </div>

    <section class="card scenario-card">
      <div class="card-header">
        <span class="card-title">选择要处理的数据</span>
      </div>
      <div class="scenario-grid">
        <button v-for="item in scenarios" :key="item.key" class="scenario-tile"
          :class="{ active: activeScenario === item.key }"
          @click="chooseScenario(item.key)">
          <span>{{ item.title }}</span>
          <strong>{{ item.action }}</strong>
          <small>{{ item.desc }}</small>
        </button>
      </div>
    </section>

    <div class="main-grid">
      <section class="card">
        <div class="card-header">
          <span class="card-title">清洗需求</span>
        </div>
        <div class="form-group">
          <label class="form-label">你希望清洗后得到什么</label>
          <textarea v-model="planForm.objective" class="form-input" rows="5"
            placeholder="例如：把政策公告清洗成适合知识库检索的段落，去掉导航、广告、重复内容，并保留来源链接和发布时间。"></textarea>
        </div>
        <div class="soft-options">
          <label>
            <span>数据规模</span>
            <select v-model="planForm.scale" class="form-input">
              <option value="small">少量，先试跑</option>
              <option value="medium">日常批量</option>
              <option value="large">大量文档</option>
              <option value="very_large">超大规模</option>
            </select>
          </label>
          <label>
            <span>清洗结果</span>
            <select v-model="resultTarget" class="form-input" @change="syncTarget">
              <option value="job_dwd">进入岗位库</option>
              <option value="rag">进入知识库</option>
              <option value="dedup">生成去重结果</option>
              <option value="export">导出清洗文件</option>
            </select>
          </label>
        </div>
        <div class="form-group">
          <label class="form-label">特别要求</label>
          <input v-model="planForm.constraints" class="form-input" placeholder="例如：不要误删政策条款；需要记录过滤原因；先抽样审核再全量处理。" />
        </div>
        <button class="btn btn-primary full-btn" :disabled="planning || !planForm.objective.trim()" @click="generatePlan">
          {{ planning ? '正在生成方案...' : '生成清洗方案' }}
        </button>
        <div v-if="planMessage" class="inline-message">{{ planMessage }}</div>
      </section>

      <section class="card">
        <div class="card-header">
          <span class="card-title">执行方案</span>
          <button v-if="plan" class="btn btn-sm" @click="showAdvanced = !showAdvanced">
            {{ showAdvanced ? '收起高级信息' : '查看高级信息' }}
          </button>
        </div>
        <div v-if="!plan" class="empty-plan">
          选择场景后生成方案。这里会展示普通管理员能看懂的执行步骤、检查点和下一步动作。
        </div>
        <template v-else>
          <div class="plan-header">
            <span class="status-pill">{{ businessToolkitName(plan.recommended_toolkit) }}</span>
            <div>
              <strong>{{ plan.title || '清洗方案草稿' }}</strong>
              <p>{{ plan.summary }}</p>
            </div>
          </div>

          <div class="step-list">
            <div v-for="(step, index) in normalizedStages" :key="index" class="step-item">
              <span>{{ index + 1 }}</span>
              <div>
                <strong>{{ step.name }}</strong>
                <p>{{ step.output }}</p>
              </div>
            </div>
          </div>

          <div class="check-panel">
            <strong>上线前确认</strong>
            <ul>
              <li v-for="gate in normalizedGates" :key="gate">{{ gate }}</li>
            </ul>
          </div>

          <div class="action-row">
            <button class="btn btn-primary" v-if="canRunInternalPlan" @click="runPipeline">按此方案清洗岗位数据</button>
            <button class="btn" @click="copyPlanSummary">复制方案摘要</button>
            <button class="btn" @click="copyActiveArtifact">复制交付文件</button>
          </div>

          <div v-if="showAdvanced" class="advanced-box">
            <div class="tabs">
              <button v-for="tab in tabs" :key="tab.key" class="tab-btn" :class="{ active: activeTab === tab.key }" @click="activeTab = tab.key">
                {{ tab.label }}
              </button>
            </div>
            <pre class="artifact"><code>{{ activeArtifact }}</code></pre>
          </div>
        </template>
      </section>
    </div>

    <div class="secondary-grid">
      <section class="card">
        <div class="card-header">
          <span class="card-title">清洗规则</span>
          <button class="btn btn-sm btn-primary" @click="openRuleDialog">+ 新建规则</button>
        </div>
        <div class="rule-list">
          <div v-for="rule in rules" :key="rule.id" class="rule-item" :class="{ disabled: !rule.enabled }">
            <div>
              <strong>{{ rule.name }}</strong>
              <p>{{ fieldLabel(rule.field) }} · {{ ruleTypeLabel(rule.rule_type) }} · {{ rule.description || rule.pattern || mappingPreview(rule.mapping) || '未填写说明' }}</p>
            </div>
            <div class="rule-actions">
              <button class="btn btn-text btn-xs" @click="toggleRule(rule)">{{ rule.enabled ? '禁用' : '启用' }}</button>
              <button class="btn btn-text btn-xs" @click="editRule(rule)">编辑</button>
              <button class="btn btn-text btn-xs danger" @click="deleteRule(rule)">删除</button>
            </div>
          </div>
          <div v-if="!rules.length" class="empty-small">暂无规则。先跑一轮清洗，再根据异常样本补充规则。</div>
        </div>
      </section>

      <section class="card">
        <div class="card-header">
          <span class="card-title">最近清洗结果</span>
          <button class="btn btn-sm" @click="fetchCleanedJobs">刷新</button>
        </div>
        <table class="data-table compact-table">
          <thead>
            <tr><th>标题</th><th>公司</th><th>城市</th><th>分类</th></tr>
          </thead>
          <tbody>
            <tr v-for="job in cleanedJobs" :key="job.id">
              <td>{{ job.title }}</td>
              <td>{{ job.company || '-' }}</td>
              <td>{{ job.city || '-' }}</td>
              <td><span class="tag tag-info">{{ job.category || '-' }}</span></td>
            </tr>
            <tr v-if="!cleanedJobs.length">
              <td colspan="4" class="empty-cell">暂无清洗结果。</td>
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
          <div class="soft-options">
            <label>
              <span>字段</span>
              <select v-model="ruleForm.field" class="form-input">
                <option value="title">标题</option>
                <option value="company">公司</option>
                <option value="salary_text">薪资</option>
                <option value="city">城市</option>
                <option value="education">学历</option>
                <option value="experience">经验</option>
              </select>
            </label>
            <label>
              <span>处理方式</span>
              <select v-model="ruleForm.rule_type" class="form-input">
                <option value="replace">替换</option>
                <option value="regex">按正则替换</option>
                <option value="map">映射表</option>
                <option value="remove">移除</option>
              </select>
            </label>
          </div>
          <div v-if="ruleForm.rule_type === 'map'" class="form-group">
            <label class="form-label">映射表 JSON</label>
            <textarea v-model="ruleForm.mappingText" class="form-input code-input" rows="4" placeholder='{"成都市":"成都","四川成都":"成都"}'></textarea>
          </div>
          <div v-else class="soft-options">
            <label>
              <span>匹配内容</span>
              <input v-model="ruleForm.pattern" class="form-input" placeholder="例如：成都市|四川成都" />
            </label>
            <label>
              <span>替换为</span>
              <input v-model="ruleForm.replacement" class="form-input" placeholder="例如：成都" />
            </label>
          </div>
          <div class="form-group">
            <label class="form-label">说明</label>
            <input v-model="ruleForm.description" class="form-input" placeholder="这条规则解决什么问题" />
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
          <span class="card-title">清洗完成</span>
          <button class="btn btn-text" @click="pipelineResult = null">关闭</button>
        </div>
        <div class="result-stats">
          <div><strong>{{ pipelineResult.total }}</strong><span>处理</span></div>
          <div><strong>{{ pipelineResult.cleaned }}</strong><span>入库</span></div>
          <div><strong>{{ pipelineResult.duplicates_skipped }}</strong><span>去重</span></div>
          <div><strong>{{ pipelineResult.errors }}</strong><span>错误</span></div>
        </div>
        <button class="btn btn-primary full-btn" @click="pipelineResult = null">知道了</button>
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
const activeTab = ref('script')
const activeScenario = ref('rag')
const resultTarget = ref('rag')
const planning = ref(false)
const planMessage = ref('')
const showAdvanced = ref(false)
const showAddRule = ref(false)
const editingRule = ref<any>(null)
const pipelineResult = ref<any>(null)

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

const ruleForm = ref({
  name: '',
  field: 'city',
  rule_type: 'replace',
  pattern: '',
  replacement: '',
  mappingText: '{}',
  description: '',
})

const scenarios = [
  {
    key: 'jobs',
    title: '岗位数据',
    action: '整理入岗位库',
    desc: '清洗招聘岗位、薪资、城市、学历等字段。',
  },
  {
    key: 'rag',
    title: '知识库资料',
    action: '整理成可检索文档',
    desc: '清洗政策、公告、网页正文，进入 RAG。',
  },
  {
    key: 'dedup',
    title: '重复内容',
    action: '合并和去重',
    desc: '减少重复召回、重复政策和相似段落。',
  },
  {
    key: 'web',
    title: '大批量网页',
    action: '先出执行方案',
    desc: '适合海量网页、文档、多来源数据治理。',
  },
]

const tabs = [
  { key: 'script', label: '交付脚本' },
  { key: 'yaml', label: '配置 YAML' },
  { key: 'toml', label: '去重配置' },
]

const enabledRules = computed(() => rules.value.filter(r => r.enabled).length)
const externalReadyText = computed(() => {
  const count = Object.entries(environment.value).filter(([key, ready]) => key !== 'ray' && key !== 'pyspark' && ready).length
  return count ? `${count} 项` : '按需接入'
})
const normalizedStages = computed(() => {
  const stages = Array.isArray(plan.value?.stages) ? plan.value.stages : []
  if (stages.length) {
    return stages.map((item: any) => ({
      name: item.name || item.title || '执行步骤',
      output: item.output || item.description || item.owner || '完成该阶段产物',
    }))
  }
  return [
    { name: '抽样检查', output: '先看样本质量和常见脏数据。' },
    { name: '生成方案', output: '生成规则、配置或脚本草稿。' },
    { name: '小批试跑', output: '确认误删率、去重率和保留字段。' },
    { name: '全量处理', output: '通过后再全量执行并回流业务系统。' },
  ]
})
const normalizedGates = computed(() => {
  const gates = Array.isArray(plan.value?.quality_gates) ? plan.value.quality_gates : []
  return gates.length ? gates : ['先用样本试跑', '保留来源和过滤原因', '人工确认后再全量执行']
})
const activeArtifact = computed(() => {
  if (!plan.value) return ''
  if (activeTab.value === 'yaml') return plan.value.yaml_config || '该方案暂无 YAML 配置。'
  if (activeTab.value === 'toml') return plan.value.toml_config || '该方案暂无 TOML 配置。'
  return plan.value.runner_script || '该方案暂无脚本。'
})
const canRunInternalPlan = computed(() => plan.value?.recommended_toolkit === 'internal_job_pipeline')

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
    const res: any = await api.get('/api/v1/datacollection/jobs?page_size=10')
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

function chooseScenario(key: string) {
  activeScenario.value = key
  fillScenario(key)
}

function fillScenario(type: string) {
  if (type === 'jobs') {
    resultTarget.value = 'job_dwd'
    planForm.value = {
      ...planForm.value,
      objective: '把采集来的招聘岗位整理成可搜索、可推荐、可进入知识库的标准岗位数据，重点处理薪资、城市、学历、岗位分类和重复岗位。',
      data_type: 'structured',
      scale: 'medium',
      input_path: 'database:odds_collected_records',
      output_path: 'database:dwd_job_posts',
      constraints: '保留来源链接，清洗后写入岗位库并进入向量库。',
    }
  } else if (type === 'dedup') {
    resultTarget.value = 'dedup'
    planForm.value = {
      ...planForm.value,
      objective: '对知识库切片和政策文档做重复内容治理，减少重复召回，保留更完整、更权威的版本。',
      data_type: 'unstructured',
      scale: 'large',
      input_path: 'data/knowledge/chunks.jsonl',
      output_path: 'data/knowledge/chunks_dedup.jsonl',
      constraints: '不要误删政策条款，输出重复簇报告，阈值需要能调整。',
    }
  } else if (type === 'web') {
    resultTarget.value = 'export'
    planForm.value = {
      ...planForm.value,
      objective: '治理大批量网页抓取内容，过滤广告、导航、乱码、低质量页面和重复页面，产出可继续入库的干净语料。',
      data_type: 'web',
      scale: 'very_large',
      input_path: 'data/raw/web/*.jsonl',
      output_path: 'data/cleaned/web/',
      constraints: '先抽样审核再全量执行，所有丢弃内容要记录原因。',
    }
  } else {
    resultTarget.value = 'rag'
    planForm.value = {
      ...planForm.value,
      objective: '把就业政策、招聘公告、学校通知等资料整理成适合知识库检索的高质量段落，去掉导航噪声、重复段落和低价值内容。',
      data_type: 'unstructured',
      scale: 'large',
      input_path: 'data/raw/policies.jsonl',
      output_path: 'data/cleaned/policies_for_rag.jsonl',
      constraints: '保留标题、发布时间、来源链接，记录过滤原因，产物进入 RAG 知识库。',
    }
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
  planning.value = true
  planMessage.value = ''
  try {
    const res: any = await api.post('/api/v1/datacollection/cleaning/plan', planForm.value)
    plan.value = res.data
    activeTab.value = plan.value?.runner_script ? 'script' : 'yaml'
    showAdvanced.value = false
    planMessage.value = '已生成清洗方案，请先检查步骤和上线前确认项。'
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

function businessToolkitName(id: string) {
  const map: Record<string, string> = {
    internal_job_pipeline: '可直接执行',
    data_juicer: '需交付批处理',
    dolma: '需交付大规模语料处理',
    text_dedup: '需交付去重处理',
  }
  return map[id] || '方案草稿'
}

function fieldLabel(field: string) {
  const map: Record<string, string> = { title: '标题', company: '公司', salary_text: '薪资', city: '城市', education: '学历', experience: '经验' }
  return map[field] || field
}

function ruleTypeLabel(type: string) {
  const map: Record<string, string> = { replace: '替换', regex: '正则', map: '映射', remove: '移除' }
  return map[type] || type
}

function mappingPreview(mapping: any) {
  if (!mapping || typeof mapping !== 'object') return ''
  return Object.keys(mapping).slice(0, 3).join(', ')
}

async function copyPlanSummary() {
  if (!plan.value) return
  const text = [
    plan.value.title || '清洗方案',
    plan.value.summary || '',
    '',
    ...normalizedStages.value.map((item, index) => `${index + 1}. ${item.name}: ${item.output}`),
    '',
    '上线前确认：',
    ...normalizedGates.value.map(item => `- ${item}`),
  ].join('\n')
  try {
    await navigator.clipboard.writeText(text)
    planMessage.value = '已复制方案摘要'
  } catch {
    planMessage.value = '复制失败，可手动选择内容'
  }
}

async function copyActiveArtifact() {
  try {
    await navigator.clipboard.writeText(activeArtifact.value)
    planMessage.value = '已复制交付文件'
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
  gap: 16px;
  align-items: flex-start;
  margin-bottom: 16px;
}
.page-subtitle {
  margin: -4px 0 0;
  color: var(--text-tertiary);
  font-size: 13px;
  line-height: 1.6;
}
.head-actions, .action-row, .dialog-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.health-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}
.health-strip > div {
  border: 1px solid var(--border-light);
  background: var(--bg-primary);
  padding: 12px 14px;
}
.health-label, .health-strip small {
  display: block;
  color: var(--text-tertiary);
  font-size: 12px;
}
.health-strip strong {
  display: block;
  margin: 6px 0 2px;
  font-size: 22px;
  color: var(--text-primary);
}
.scenario-card {
  margin-bottom: 16px;
}
.scenario-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}
.scenario-tile {
  text-align: left;
  border: 1px solid var(--border-light);
  background: var(--bg-primary);
  padding: 12px;
  cursor: pointer;
  color: var(--text-primary);
}
.scenario-tile.active {
  border-color: var(--accent-sage);
  box-shadow: inset 0 0 0 1px var(--accent-sage);
}
.scenario-tile span, .scenario-tile small {
  display: block;
  color: var(--text-tertiary);
  font-size: 12px;
}
.scenario-tile strong {
  display: block;
  margin: 6px 0;
  font-size: 15px;
}
.main-grid, .secondary-grid {
  display: grid;
  grid-template-columns: minmax(360px, 0.9fr) minmax(520px, 1.1fr);
  gap: 20px;
  align-items: start;
}
.secondary-grid {
  margin-top: 20px;
}
.soft-options {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.soft-options label span {
  display: block;
  margin-bottom: 6px;
  color: var(--text-secondary);
  font-size: 13px;
}
.full-btn {
  width: 100%;
  margin-top: 12px;
}
.inline-message {
  margin-top: 10px;
  padding: 8px 10px;
  border: 1px solid var(--border-light);
  background: var(--bg-secondary);
  color: var(--text-secondary);
  font-size: 12px;
}
.empty-plan, .empty-small {
  padding: 36px 14px;
  text-align: center;
  color: var(--text-tertiary);
  font-size: 14px;
}
.empty-small {
  padding: 22px 12px;
}
.plan-header {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 12px;
  align-items: start;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--border-light);
}
.plan-header p {
  margin: 5px 0 0;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.6;
}
.status-pill {
  border: 1px solid var(--accent-sage);
  color: var(--accent-sage);
  padding: 3px 8px;
  font-size: 12px;
}
.step-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 14px;
}
.step-item {
  display: grid;
  grid-template-columns: 28px 1fr;
  gap: 10px;
}
.step-item > span {
  width: 24px;
  height: 24px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: var(--bg-secondary);
  border: 1px solid var(--border-light);
  font-size: 12px;
}
.step-item p {
  margin: 3px 0 0;
  color: var(--text-tertiary);
  font-size: 12px;
  line-height: 1.5;
}
.check-panel {
  margin: 14px 0;
  padding: 12px;
  background: var(--bg-secondary);
  border: 1px solid var(--border-light);
}
.check-panel ul {
  margin: 8px 0 0 18px;
  padding: 0;
  color: var(--text-secondary);
  font-size: 12px;
  line-height: 1.7;
}
.advanced-box {
  margin-top: 14px;
  border-top: 1px solid var(--border-light);
  padding-top: 12px;
}
.tabs {
  display: flex;
  gap: 6px;
  margin-bottom: 10px;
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
.artifact {
  max-height: 360px;
  overflow: auto;
  background: #111827;
  color: #e5e7eb;
  padding: 14px;
  font-size: 12px;
  line-height: 1.6;
}
.rule-list {
  max-height: 360px;
  overflow-y: auto;
}
.rule-item {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 0;
  border-bottom: 1px solid var(--border-light);
}
.rule-item.disabled {
  opacity: 0.55;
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
.danger {
  color: var(--danger);
}
.compact-table td {
  font-size: 13px;
}
.empty-cell {
  text-align: center;
  padding: 36px;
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
  .health-strip, .scenario-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .main-grid, .secondary-grid { grid-template-columns: 1fr; }
}
@media (max-width: 720px) {
  .page-head { flex-direction: column; }
  .health-strip, .scenario-grid, .soft-options { grid-template-columns: 1fr; }
}
</style>
