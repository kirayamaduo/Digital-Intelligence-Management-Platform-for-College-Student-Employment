<template>
  <div class="cleaning-page page-container">
    <!-- 页面标题 -->
    <h2 class="section-title">数据清洗中心</h2>

    <!-- 顶部统计概览 -->
    <div class="stat-grid">
      <div class="card stat-card">
        <div class="stat-value">{{ stats.total_raw }}</div>
        <div class="stat-label">原始记录 (ODS)</div>
        <div class="stat-desc">待处理: {{ stats.pending_raw }}</div>
      </div>
      <div class="card stat-card">
        <div class="stat-value">{{ stats.total_cleaned }}</div>
        <div class="stat-label">清洗后 (DWD)</div>
        <div class="stat-desc">{{ stats.cities?.length || 0 }} 个城市</div>
      </div>
      <div class="card stat-card">
        <div class="stat-value">{{ rules.length }}</div>
        <div class="stat-label">活跃清洗规则</div>
        <div class="stat-desc">{{ enabledRules }} 条启用</div>
      </div>
      <div class="card stat-card">
        <div class="stat-value">{{ stats.categories?.length || 0 }}</div>
        <div class="stat-label">岗位分类</div>
        <div class="stat-desc">{{ stats.total_cleaned > 0 ? '数据充足' : '暂无数据' }}</div>
      </div>
    </div>

    <!-- 主功能区：规则管理 + AI助手 + 数据预览 -->
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:20px;">

      <!-- 左栏：规则管理 -->
      <div class="card" style="grid-column:1;">
        <div class="card-header">
          <span class="card-title">清洗规则引擎</span>
          <button class="btn btn-sm btn-primary" @click="showAddRule = true">+ 新建规则</button>
        </div>

        <!-- 规则列表 -->
        <div style="margin-top:4px;">
          <div class="rule-item" v-for="rule in rules" :key="rule.id"
            :class="{ 'rule-disabled': !rule.enabled }">
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <div style="flex:1;">
                <div style="display:flex;align-items:center;gap:8px;">
                  <span class="tag" :class="fieldClass(rule.field)">{{ rule.field }}</span>
                  <span class="tag" :class="typeClass(rule.rule_type)">{{ rule.rule_type }}</span>
                  <strong style="font-size:14px;">{{ rule.name }}</strong>
                  <span v-if="!rule.enabled" style="font-size:11px;color:var(--text-tertiary);">(已禁用)</span>
                </div>
                <div style="font-size:12px;color:var(--text-tertiary);margin-top:2px;">
                  {{ rule.pattern || rule.mapping ? Object.keys(rule.mapping).slice(0,3).join(', ') : '' }}
                  <span v-if="rule.replacement"> → {{ rule.replacement }}</span>
                </div>
              </div>
              <div style="display:flex;gap:4px;">
                <button class="btn btn-text btn-xs" @click="toggleRule(rule)">{{ rule.enabled ? '禁用' : '启用' }}</button>
                <button class="btn btn-text btn-xs" @click="editRule(rule)">编辑</button>
                <button class="btn btn-text btn-xs" style="color:var(--accent-cinnabar);" @click="deleteRule(rule)">删除</button>
              </div>
            </div>
          </div>
          <div v-if="!rules.length" style="text-align:center;padding:32px;color:var(--text-tertiary);font-size:14px;">
            暂无清洗规则。点击「新建规则」或使用 AI 助手自动生成
          </div>
        </div>
      </div>

      <!-- 右栏：AI 清洗助手 -->
      <div class="card" style="grid-column:2;display:flex;flex-direction:column;">
        <div class="card-header">
          <span class="card-title">🤖 AI 清洗助手</span>
        </div>

        <!-- AI 对话区 -->
        <div class="ai-chat-area" ref="aiChatRef">
          <div v-for="(msg, i) in aiMessages" :key="i"
            style="margin-bottom:12px;font-size:13px;line-height:1.6;">
            <div v-if="msg.role === 'user'"
              style="text-align:right;">
              <div style="display:inline-block;background:var(--bg-tertiary);padding:8px 14px;border-radius:4px;max-width:90%;">
                {{ msg.content }}
              </div>
            </div>
            <div v-else style="display:flex;gap:8px;">
              <span style="color:var(--accent-vermilion);font-weight:600;">AI</span>
              <div style="flex:1;">
                <div>{{ msg.content }}</div>
                <div v-if="msg.actions?.length" style="margin-top:6px;display:flex;gap:6px;flex-wrap:wrap;">
                  <button v-for="(act, j) in msg.actions" :key="j"
                    class="btn btn-sm" @click="executeAction(act)"
                    style="font-size:12px;">{{ act.label }}</button>
                </div>
              </div>
            </div>
          </div>
          <div v-if="aiLoading" style="color:var(--text-tertiary);font-size:13px;">
            AI 思考中...
          </div>
        </div>

        <!-- AI 快捷操作 -->
        <div style="display:flex;gap:6px;margin-top:8px;flex-wrap:wrap;">
          <button class="btn btn-sm" @click="aiQuickAction('analyze')">🔍 分析数据质量</button>
          <button class="btn btn-sm" @click="aiBatchClean">🧹 批量智能清洗</button>
          <button class="btn btn-sm" @click="aiQuickAction('suggest_rule')">💡 建议清洗规则</button>
          <button class="btn btn-sm" @click="runPipeline">⚡ 一键运行管道</button>
        </div>

        <!-- AI 输入框 -->
        <div style="display:flex;gap:8px;margin-top:10px;border-top:1px solid var(--border-light);padding-top:10px;">
          <input v-model="aiInput" class="form-input" style="flex:1;font-size:13px;"
            placeholder="输入自然语言指令，如：把成都市全部改成成都" @keyup.enter="sendAiMessage" />
          <button class="btn btn-primary" @click="sendAiMessage" :disabled="!aiInput.trim() || aiLoading">
            {{ aiLoading ? '处理中...' : '发送' }}
          </button>
        </div>
      </div>
    </div>

    <!-- 清洗结果预览 -->
    <div class="card" style="margin-top:20px;">
      <div class="card-header">
        <span class="card-title">清洗数据预览</span>
        <button class="btn btn-sm" @click="fetchCleanedJobs" style="font-size:12px;">刷新</button>
      </div>
      <table class="data-table">
        <thead>
          <tr>
            <th>标题</th>
            <th>公司</th>
            <th>薪资</th>
            <th>城市</th>
            <th>学历</th>
            <th>分类</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="job in cleanedJobs" :key="job.id">
            <td>{{ job.title }}</td>
            <td>{{ job.company || '-' }}</td>
            <td><span class="tag tag-success">{{ job.salary_display || '面议' }}</span></td>
            <td>{{ job.city }}</td>
            <td>{{ job.education }}</td>
            <td><span class="tag tag-info">{{ job.category }}</span></td>
          </tr>
          <tr v-if="!cleanedJobs.length">
            <td colspan="6" style="text-align:center;padding:48px;color:var(--text-tertiary);">
              暂无数据。先运行数据采集或一键清洗管道
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 新建规则对话框 -->
    <div v-if="showAddRule" class="dialog-overlay" @click.self="showAddRule = false">
      <div class="card" style="width:520px;margin:auto;position:relative;top:50%;transform:translateY(-50%);">
        <div class="card-header">
          <span class="card-title">{{ editingRule ? '编辑规则' : '新建清洗规则' }}</span>
          <button class="btn btn-text" @click="showAddRule = false">关闭</button>
        </div>
        <form @submit.prevent="saveRule">
          <div class="form-group">
            <label class="form-label">规则名称</label>
            <input v-model="ruleForm.name" class="form-input" required placeholder="如：成都城市标准化" />
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;">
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
                <option value="replace">替换 (replace)</option>
                <option value="regex">正则 (regex)</option>
                <option value="map">映射表 (map)</option>
                <option value="remove">移除 (remove)</option>
              </select>
            </div>
          </div>
          <div v-if="ruleForm.rule_type === 'map'" class="form-group">
            <label class="form-label">映射表（JSON格式）</label>
            <textarea v-model="ruleForm.mappingText" class="form-input" rows="4"
              placeholder='{"成都市":"成都","四川成都":"成都","北京市":"北京"}'></textarea>
          </div>
          <div v-else style="display:grid;grid-template-columns:1fr 1fr;gap:12px;">
            <div class="form-group">
              <label class="form-label">匹配模式</label>
              <input v-model="ruleForm.pattern" class="form-input" placeholder="如：成都市 或 ^成都" />
            </div>
            <div class="form-group">
              <label class="form-label">替换为</label>
              <input v-model="ruleForm.replacement" class="form-input" placeholder="如：成都" />
            </div>
          </div>
          <div class="form-group">
            <label class="form-label">说明</label>
            <input v-model="ruleForm.description" class="form-input" placeholder="规则作用说明..." />
          </div>
          <div style="display:flex;gap:12px;justify-content:flex-end;">
            <button type="button" class="btn" @click="showAddRule = false">取消</button>
            <button type="submit" class="btn btn-primary">{{ editingRule ? '保存' : '创建' }}</button>
          </div>
        </form>
      </div>
    </div>

    <!-- 管道运行结果 -->
    <div v-if="pipelineResult" class="dialog-overlay" @click.self="pipelineResult = false">
      <div class="card" style="width:400px;margin:auto;position:relative;top:50%;transform:translateY(-50%);">
        <div class="card-header">
          <span class="card-title">管道运行结果</span>
          <button class="btn btn-text" @click="pipelineResult = false">关闭</button>
        </div>
        <div style="display:grid;grid-template-columns:repeat(2,1fr);gap:12px;text-align:center;">
          <div class="stat-card" style="padding:16px;">
            <div class="stat-value">{{ pipelineResult.total }}</div>
            <div class="stat-label">总处理</div>
          </div>
          <div class="stat-card" style="padding:16px;">
            <div class="stat-value">{{ pipelineResult.cleaned }}</div>
            <div class="stat-label">清洗入库</div>
          </div>
          <div class="stat-card" style="padding:16px;">
            <div class="stat-value">{{ pipelineResult.duplicates_skipped }}</div>
            <div class="stat-label">重复跳过</div>
          </div>
          <div class="stat-card" style="padding:16px;">
            <div class="stat-value">{{ pipelineResult.errors }}</div>
            <div class="stat-label">错误</div>
          </div>
        </div>
        <button class="btn btn-primary" style="width:100%;margin-top:12px;" @click="pipelineResult = false">确认</button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, nextTick } from 'vue'
import api from '../../api'

// ====== 状态 ======
const stats = ref<any>({ total_raw: 0, pending_raw: 0, total_cleaned: 0, cities: [], categories: [] })
const rules = ref<any[]>([])
const cleanedJobs = ref<any[]>([])
const aiMessages = ref<any[]>([])
const aiInput = ref('')
const aiLoading = ref(false)
const showAddRule = ref(false)
const editingRule = ref<any>(null)
const pipelineResult = ref<any>(null)
const aiChatRef = ref<HTMLDivElement>()

const ruleForm = ref({
  name: '', field: 'city', rule_type: 'replace',
  pattern: '', replacement: '', mappingText: '{}', description: '',
})

const enabledRules = computed(() => rules.value.filter(r => r.enabled).length)

// ====== 方法 ======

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
    const res: any = await api.get('/api/v1/datacollection/jobs?page_size=20')
    cleanedJobs.value = res.data?.items || []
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
    if (editingRule.value) {
      await api.put(`/api/v1/datacollection/cleaning/rules/${editingRule.value.id}`, body)
    } else {
      await api.post('/api/v1/datacollection/cleaning/rules', body)
    }
    showAddRule.value = false
    editingRule.value = null
    resetRuleForm()
    fetchRules()
  } catch {}
}

function resetRuleForm() {
  ruleForm.value = { name: '', field: 'city', rule_type: 'replace', pattern: '', replacement: '', mappingText: '{}', description: '' }
}

async function runPipeline() {
  try {
    const res: any = await api.post('/api/v1/datacollection/cleaning/run', {})
    pipelineResult.value = res.data
    fetchStats()
    fetchCleanedJobs()
  } catch {}
}

// ====== AI 助手 ======

function addAiMsg(role: string, content: string, actions?: any[]) {
  aiMessages.value.push({ role, content, actions: actions || [] })
  nextTick(() => {
    if (aiChatRef.value) aiChatRef.value.scrollTop = aiChatRef.value.scrollHeight
  })
}

async function sendAiMessage() {
  const text = aiInput.value.trim()
  if (!text || aiLoading.value) return
  aiInput.value = ''
  addAiMsg('user', text)
  aiLoading.value = true

  try {
    const res: any = await api.post('/api/v1/datacollection/cleaning/ai-assist', {
      action: 'chat',
      text,
      records: [],
    })
    const reply = res.data?.reply || '暂时无法处理该请求'
    let replyText = typeof reply === 'string' ? reply : JSON.stringify(reply)
    addAiMsg('assistant', replyText)
  } catch {
    addAiMsg('assistant', '⚠️ AI 助手暂时不可用，请稍后再试')
  }
  aiLoading.value = false
}

async function aiQuickAction(action: string) {
  const labels: Record<string, string> = {
    'analyze': '🔍 分析数据质量',
    'suggest_rule': '💡 建议清洗规则',
  }
  addAiMsg('user', labels[action] || action)
  aiLoading.value = true

  try {
    const res: any = await api.post('/api/v1/datacollection/cleaning/ai-assist', {
      action,
      records: [],
    })
    const data = res.data
    let replyText = ''
    let actions: any[] = []

    if (action === 'analyze') {
      replyText = data?.analysis || '分析完成'
    } else if (action === 'suggest_rule') {
      replyText = data?.suggestions || '分析完成'
      actions = [{ label: '应用建议规则', action: 'apply_suggestions' }]
    }

    addAiMsg('assistant', typeof replyText === 'string' ? replyText : JSON.stringify(replyText), actions)
  } catch {
    addAiMsg('assistant', '⚠️ AI 分析失败')
  }
  aiLoading.value = false
}

async function aiBatchClean() {
  addAiMsg('user', '🧹 批量智能清洗未处理数据')
  aiLoading.value = true

  try {
    const res: any = await api.post('/api/v1/datacollection/cleaning/ai-assist', {
      action: 'batch_clean',
      records: [],
    })
    const msg = res.data?.message || `清洗完成: ${res.data?.cleaned || 0}条`
    addAiMsg('assistant', msg)
    fetchStats()
    fetchCleanedJobs()
  } catch {
    addAiMsg('assistant', '⚠️ 批量清洗失败')
  }
  aiLoading.value = false
}

function executeAction(act: any) {
  if (act.action === 'apply_suggestions') {
    // Refresh rules after AI suggestions
    fetchRules()
    addAiMsg('assistant', '✅ 已刷新规则列表，请查看新建议的规则')
  }
}

function fieldClass(field: string) {
  const map: Record<string, string> = { city: 'tag-info', education: 'tag-warning', salary_text: 'tag-success', title: '', company: '' }
  return map[field] || ''
}
function typeClass(type: string) {
  const map: Record<string, string> = { replace: '', regex: 'tag-info', map: 'tag-warning', remove: 'tag-danger' }
  return map[type] || ''
}

onMounted(() => {
  fetchStats()
  fetchRules()
  fetchCleanedJobs()
  addAiMsg('assistant', '你好！我是 AI 清洗助手。我可以：\n1️⃣ 分析数据质量 → 点击"分析数据质量"\n2️⃣ 建议清洗规则 → 点击"建议清洗规则"\n3️⃣ 批量清洗数据 → 点击"批量智能清洗"\n4️⃣ 回答清洗相关问题 → 直接输入问题')
})
</script>

<style scoped>
.rule-item {
  padding: 10px 0;
  border-bottom: 1px solid var(--border-light);
}
.rule-item:last-child { border-bottom: none; }
.rule-disabled { opacity: 0.5; }

.ai-chat-area {
  flex: 1;
  overflow-y: auto;
  max-height: 360px;
  min-height: 200px;
  padding: 8px 0;
}

.btn-xs {
  font-size: 11px;
  padding: 2px 6px;
}

.stat-desc {
  font-size: 12px;
  color: var(--text-tertiary);
  margin-top: 2px;
}
</style>
