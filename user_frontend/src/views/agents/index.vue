<template>
  <div>
    <!-- 选择数字员工 -->
    <div v-if="!current">
      <section class="experience-hero">
        <div>
          <div class="hero-kicker">AI STAFF ROOM</div>
          <h2 class="hero-title">把问题交给对应的数字员工</h2>
          <p class="hero-copy">
            每个数字员工都有固定角色和受控技能。涉及岗位、政策、问数、简历和面试时，优先让它调用平台数据和业务工具，而不是只给泛泛建议。
          </p>
          <div class="prompt-strip">
            <button v-for="p in featuredPrompts" :key="p" class="prompt-chip" @click="quickStart(p)">⌁ {{ p }}</button>
          </div>
        </div>
        <div class="hero-panel">
          <div class="hero-panel-title">协作方式</div>
          <div class="check-list">
            <div class="check-row done"><span class="check-dot">✓</span><span>先选角色，再描述你的真实目标</span></div>
            <div class="check-row done"><span class="check-dot">✓</span><span>需要数据时让它说明查询依据</span></div>
            <div class="check-row done"><span class="check-dot">✓</span><span>把结果继续带去简历、面试、讨论组</span></div>
          </div>
        </div>
      </section>

      <div v-if="loadingList" class="loading-stack">
        <div class="skeleton-card"></div>
        <div class="skeleton-card"></div>
      </div>
      <div v-else-if="!agents.length" class="state-panel">
        <div class="state-icon">AI</div>
        <div class="state-title">暂无可用数字员工</div>
        <div class="state-copy">请等待管理员在后台启用。启用后这里会出现可直接对话的业务型助手。</div>
      </div>
      <div v-else class="agent-grid">
        <div v-for="a in agents" :key="a.id" class="agent-card">
          <div class="agent-avatar">{{ (a.name || 'AI').slice(0,1) }}</div>
          <div class="row" style="justify-content:space-between;">
            <h3 style="margin:0;font-size:16px;">{{ a.name }}</h3>
            <span class="tag">{{ a.role_type }}</span>
          </div>
          <p style="margin:10px 0 14px;font-size:13px;">{{ shortPrompt(a.system_prompt) }}</p>
          <div class="muted" style="font-size:12px;margin-bottom:16px;">技能：{{ (a.skills || []).join('、') || '—' }}</div>
          <div class="prompt-strip" style="margin-bottom:16px;">
            <button v-for="p in suggestionsFor(a).slice(0, 2)" :key="p" class="prompt-chip" @click="startWith(a, p)">{{ p }}</button>
          </div>
          <button class="btn btn-primary btn-sm" @click="enter(a)">开始对话</button>
        </div>
      </div>
    </div>

    <!-- 会话界面 -->
    <div v-else class="chat-shell">
      <div class="chat-left">
        <div style="padding:16px;border-bottom:1px solid var(--border-light);">
          <div class="row">
            <div class="agent-avatar" style="margin-bottom:0;">{{ (current.name || 'AI').slice(0,1) }}</div>
            <div>
              <div style="font-weight:600;">{{ current.name }}</div>
              <div class="muted" style="font-size:12px;">{{ current.role_type }}</div>
            </div>
          </div>
          <div class="row" style="margin-top:14px;gap:8px;">
            <button class="btn btn-primary btn-sm" style="flex:1;justify-content:center;" @click="newConversation">＋ 新会话</button>
            <button class="btn btn-sm" style="flex:1;justify-content:center;" @click="leaveAgent">切换员工</button>
          </div>
        </div>

        <div class="conv-list">
          <div class="conv-list-title">历史会话</div>
          <div v-if="loadingConvs" class="muted" style="padding:6px 16px;font-size:12px;">加载中…</div>
          <div v-else-if="!conversations.length" class="muted" style="padding:6px 16px;font-size:12px;">还没有历史会话，开始提问即可自动保存。</div>
          <div
            v-for="c in conversations"
            :key="c.id"
            class="conv-item"
            :class="{ active: c.id === conversationId }"
            @click="openConversation(c)"
          >
            <div class="conv-item-main">
              <div class="conv-item-title">{{ c.title || '新会话' }}</div>
              <div class="conv-item-time">{{ formatConvTime(c.last_message_at) }}</div>
            </div>
            <button class="conv-del" title="删除会话" @click.stop="removeConversation(c)">×</button>
          </div>
        </div>

        <div style="padding:12px 16px;border-top:1px solid var(--border-light);">
          <div class="muted" style="font-size:12px;letter-spacing:0.05em;line-height:1.9;">
            技能：{{ (current.skills || []).join('、') || '—' }}<br>
            模型：{{ current.model }}
          </div>
        </div>
      </div>

      <div class="chat-right" style="height:620px;">
        <div style="padding:16px 24px;border-bottom:1px solid var(--border-light);">
          <h3 style="margin:0;font-size:16px;">与 {{ current.name }} 对话</h3>
          <p class="muted" style="font-size:12px;margin:4px 0 0;">问题涉及数据时，数字员工会调用受控技能查询后作答</p>
        </div>

        <div ref="msgBox" style="flex:1;overflow-y:auto;padding:16px 24px;">
          <div v-if="!messages.length" class="state-panel">
            <div class="state-icon">{{ (current.name || 'AI').slice(0,1) }}</div>
            <div class="state-title">{{ current.name }} 可以怎么帮你</div>
            <div class="state-copy">{{ roleGuide(current) }}</div>
            <div class="prompt-strip" style="justify-content:center;">
              <button v-for="p in suggestionsFor(current).slice(0, 3)" :key="p" class="prompt-chip" @click="usePrompt(p)">{{ p }}</button>
            </div>
          </div>
          <div v-for="(m, i) in messages" :key="i" class="msg-row" :style="{ textAlign: m.who === 'me' ? 'right' : 'left' }">
            <div class="msg-meta">
              <span v-if="m.who === 'agent'" style="color:var(--accent-sage);font-weight:600;">AI · {{ current.name }}</span>
              <span v-else>我</span>
            </div>
            <div v-if="m.who === 'agent' && m.pendingTools && m.pendingTools.length && !(m.tools && m.tools.length)" class="skill-trace pending">
              <div class="skill-trace-head">
                <span class="skill-trace-dot running"></span>正在调用受控技能查询…
              </div>
              <div v-for="(t, ti) in m.pendingTools" :key="ti" class="skill-trace-item">
                <span class="skill-trace-name">{{ skillLabel(t.name) }}</span>
                <span v-if="argHint(t.arguments)" class="skill-trace-arg">{{ argHint(t.arguments) }}</span>
                <span class="skill-trace-summary running">查询中…</span>
              </div>
            </div>
            <div v-if="m.who === 'agent' && m.tools && m.tools.length" class="skill-trace">
              <div class="skill-trace-head">
                <span class="skill-trace-dot"></span>已调用平台受控技能（基于真实数据/知识库作答）
              </div>
              <div v-for="(t, ti) in m.tools" :key="ti" class="skill-trace-item" :class="{ failed: t.ok === false }">
                <span class="skill-trace-name">{{ skillLabel(t.name) }}</span>
                <span v-if="argHint(t.arguments)" class="skill-trace-arg">{{ argHint(t.arguments) }}</span>
                <span class="skill-trace-summary">{{ t.summary }}</span>
              </div>
            </div>
            <div class="msg-bubble" :class="m.who === 'me' ? 'me' : 'agent'">
              <div v-if="m.who === 'agent'" class="ai-markdown" v-html="renderAi(m.text || (m.streaming ? streamingHint(m) : ''))"></div>
              <template v-else>{{ m.text }}</template>
            </div>
          </div>
        </div>

        <div style="padding:12px 24px;border-top:1px solid var(--border-light);" class="row">
          <input v-model="input" class="form-input" style="flex:1;" placeholder="输入你的问题…" @keyup.enter="send" :disabled="thinking" />
          <button class="btn btn-primary" @click="send" :disabled="thinking">发送</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, nextTick, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import api from '../../api'
import { renderAiMarkdown } from '../../utils/markdown'
import { streamSse } from '../../utils/stream'

const route = useRoute()

type ToolTrace = { name: string; arguments?: Record<string, any>; summary?: string; ok?: boolean }
type ChatMsg = { who: 'me' | 'agent'; text: string; streaming?: boolean; tools?: ToolTrace[]; pendingTools?: ToolTrace[] }

const agents = ref<any[]>([])
const loadingList = ref(false)
const current = ref<any>(null)
const messages = ref<ChatMsg[]>([])
const conversations = ref<any[]>([])
const conversationId = ref<number | null>(null)
const loadingConvs = ref(false)
const input = ref('')
const thinking = ref(false)
const msgBox = ref<HTMLDivElement>()
const featuredPrompts = [
  '我适合投哪些岗位？',
  '成都前端岗位薪资怎么样？',
  '帮我把项目经历改成简历表达',
]

const SKILL_LABELS: Record<string, string> = {
  query_career_data: '查询岗位数据',
  search_knowledge_base: '检索知识库 RAG',
  extract_keywords: '提取关键词',
  analyze_message_safety: '安全审核',
  request_site_crawl: '按需采集网页',
  analyze_user_persona: '分析用户画像',
  run_policy_job_workflow: '政策岗位匹配工作流',
}
function skillLabel(name: string) {
  return SKILL_LABELS[name] || name || '技能'
}
function argHint(args?: Record<string, any>) {
  if (!args) return ''
  const v = args.query_text || args.query || args.text || args.url || args.content
  if (!v) return ''
  const s = String(v)
  return s.length > 40 ? s.slice(0, 40) + '…' : s
}

function shortPrompt(p: string) {
  if (!p) return '专注于职业就业领域的智能助手。'
  return p.length > 60 ? p.slice(0, 60) + '…' : p
}
function renderAi(text: string) {
  return renderAiMarkdown(text)
}
function roleKey(a: any) {
  return `${a?.role_type || ''} ${a?.name || ''}`.toLowerCase()
}
function suggestionsFor(a: any) {
  const key = roleKey(a)
  if (key.includes('resume') || key.includes('简历')) {
    return ['帮我把项目经历改成 STAR 表达', '这份简历最缺哪三类证据？', '按前端岗位重写我的个人优势']
  }
  if (key.includes('interview') || key.includes('面试')) {
    return ['按前端岗位追问我 3 个问题', '我的回答哪里不够结构化？', '给我一套行为面试训练题']
  }
  if (key.includes('policy') || key.includes('政策')) {
    return ['我能申请哪些就业补贴？', '成都应届生落户政策要点是什么？', '帮我比较两条政策的适用条件']
  }
  if (key.includes('data') || key.includes('数据') || key.includes('analyst')) {
    return ['成都软件岗位薪资分布如何？', '最近采集的岗位趋势是什么？', '哪些城市更适合应届软件工程学生？']
  }
  if (key.includes('career') || key.includes('规划')) {
    return ['基于我的画像给出三条求职路线', '我下一周应该优先做什么？', '帮我拆解从学生到开发岗的能力差距']
  }
  return ['根据我的画像给出下一步建议', '帮我判断这个岗位是否适合我', '把建议整理成可执行清单']
}
function roleGuide(a: any) {
  const key = roleKey(a)
  if (key.includes('resume') || key.includes('简历')) return '把岗位要求、经历素材和量化成果讲清楚，它会更容易给出可直接写进简历的版本。'
  if (key.includes('interview') || key.includes('面试')) return '给出目标岗位和你的背景，它会按面试场景追问，并指出回答结构问题。'
  if (key.includes('policy') || key.includes('政策')) return '问政策时尽量补充城市、身份、毕业年份和申请目标，便于匹配适用条件。'
  if (key.includes('data') || key.includes('数据') || key.includes('analyst')) return '适合问岗位数量、薪资分布、城市对比和采集趋势，回答应带查询依据。'
  return '先说清楚你的目标、背景和限制条件，再让它把建议拆成下一步动作。'
}

function pickAgentByRole(role: string) {
  const r = (role || '').toLowerCase()
  const map: Record<string, string[]> = {
    career: ['career', '规划'],
    resume: ['resume', '简历'],
    interview: ['interview', '面试'],
    policy: ['policy', '政策'],
    data: ['data', '数据', 'analyst'],
  }
  const keys = map[r] || [r]
  return agents.value.find(a => keys.some(k => k && roleKey(a).includes(k)))
}

function applyContextFromQuery() {
  const role = route.query.role ? String(route.query.role) : ''
  const prefill = route.query.prefill ? String(route.query.prefill) : ''
  if (!role && !prefill) return
  const target = (role && pickAgentByRole(role)) || agents.value[0]
  if (!target) return
  if (prefill) {
    startWith(target, prefill)
  } else {
    enter(target)
  }
}

async function fetchAgents() {
  loadingList.value = true
  try {
    const res: any = await api.get('/api/v1/agents')
    agents.value = res.data || []
    applyContextFromQuery()
  } catch { agents.value = [] } finally { loadingList.value = false }
}

function enter(a: any) {
  current.value = a
  messages.value = []
  input.value = ''
  conversationId.value = null
  fetchConversations(a.id)
}
function leaveAgent() {
  current.value = null
  conversations.value = []
  conversationId.value = null
  messages.value = []
}
function newConversation() {
  conversationId.value = null
  messages.value = []
  input.value = ''
}
function streamingHint(m: ChatMsg) {
  if (m.pendingTools && m.pendingTools.length && !(m.tools && m.tools.length)) return '正在查询数据…'
  if (m.tools && m.tools.length) return '正在结合技能结果作答…'
  return '正在生成回答…'
}
function formatConvTime(t: string) {
  if (!t) return ''
  const d = new Date(t)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleString('zh-CN', { hour12: false, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

async function fetchConversations(agentId: number) {
  loadingConvs.value = true
  try {
    const res: any = await api.get('/api/v1/agents/conversations', { params: { agent_id: agentId } })
    conversations.value = res.data || []
  } catch { conversations.value = [] } finally { loadingConvs.value = false }
}

async function openConversation(c: any) {
  if (thinking.value) return
  conversationId.value = c.id
  messages.value = []
  try {
    const res: any = await api.get(`/api/v1/agents/conversations/${c.id}`)
    const rows: any[] = res.data?.messages || []
    messages.value = rows.map((m) => ({
      who: m.role === 'assistant' ? 'agent' : 'me',
      text: m.content || '',
      tools: Array.isArray(m.tools) ? m.tools : [],
    })) as ChatMsg[]
    scrollBottom()
  } catch { /* ignore */ }
}

async function removeConversation(c: any) {
  try {
    await api.delete(`/api/v1/agents/conversations/${c.id}`)
    conversations.value = conversations.value.filter((x) => x.id !== c.id)
    if (conversationId.value === c.id) newConversation()
  } catch { /* ignore */ }
}

function quickStart(prompt: string) {
  const preferred = agents.value.find(a => suggestionsFor(a).some(p => p.includes(prompt.slice(0, 4)))) || agents.value[0]
  if (!preferred) return
  startWith(preferred, prompt)
}
function startWith(a: any, prompt: string) {
  enter(a)
  input.value = prompt
  nextTick(send)
}
function usePrompt(prompt: string) {
  input.value = prompt
}

function scrollBottom() {
  nextTick(() => { if (msgBox.value) msgBox.value.scrollTop = msgBox.value.scrollHeight })
}

async function send() {
  if (!input.value.trim() || thinking.value) return
  const q = input.value
  const agentId = current.value.id
  messages.value.push({ who: 'me', text: q })
  const agentMsg: ChatMsg = { who: 'agent', text: '', streaming: true, tools: [], pendingTools: [] }
  messages.value.push(agentMsg)
  input.value = ''
  scrollBottom()
  thinking.value = true
  try {
    await streamSse(`/api/v1/agents/${agentId}/talk/stream`, { message: q, conversation_id: conversationId.value }, {
      onEvent: (event, data) => {
        if (event === 'conversation' && data?.id) {
          conversationId.value = data.id
        } else if (event === 'tool_pending' && Array.isArray(data?.tools) && data.tools.length) {
          agentMsg.pendingTools = [...data.tools]
          messages.value = [...messages.value]
          scrollBottom()
        } else if (event === 'tools' && Array.isArray(data?.tools) && data.tools.length) {
          agentMsg.tools = [...(agentMsg.tools || []), ...data.tools]
          agentMsg.pendingTools = []
          messages.value = [...messages.value]
          scrollBottom()
        }
      },
      onDelta: (text) => {
        agentMsg.text += text
        agentMsg.pendingTools = []
        messages.value = [...messages.value]
        scrollBottom()
      },
      onError: (message) => {
        agentMsg.text = agentMsg.text || message || '抱歉，数字员工暂时无法回复，请稍后再试。'
      },
    })
    if (!agentMsg.text.trim()) agentMsg.text = '（无回复）'
  } catch (e: any) {
    agentMsg.text = '抱歉，数字员工暂时无法回复，请稍后再试。'
  } finally {
    agentMsg.streaming = false
    agentMsg.pendingTools = []
    messages.value = [...messages.value]
    thinking.value = false
    scrollBottom()
    // 刷新左栏历史（新会话出现 / 标题与时间更新）
    if (current.value?.id === agentId) fetchConversations(agentId)
  }
}

onMounted(fetchAgents)
</script>

<style scoped>
.skill-trace { max-width: 78%; display: inline-block; text-align: left; }
.skill-trace-head {
  display: flex; align-items: center; gap: 6px;
  font-family: var(--font-serif); color: var(--accent-gold);
  letter-spacing: 0.03em; margin-bottom: 6px; font-size: 12px;
}
.skill-trace-dot {
  width: 6px; height: 6px; border-radius: 50%;
  background: var(--accent-gold); flex-shrink: 0;
}
.skill-trace-item {
  display: flex; flex-wrap: wrap; align-items: baseline; gap: 8px;
  padding: 4px 0; border-top: 1px dashed var(--border-light);
}
.skill-trace-item:first-of-type { border-top: none; }
.skill-trace-name {
  color: var(--accent-vermilion); font-weight: 600; flex-shrink: 0;
}
.skill-trace-item.failed .skill-trace-name { color: var(--text-tertiary); }
.skill-trace-arg {
  color: var(--text-secondary); background: var(--bg-tertiary);
  border: 1px solid var(--border-light); padding: 0 6px; font-size: 11px;
}
.skill-trace-summary { color: var(--text-tertiary); flex: 1; min-width: 120px; }

/* 工具调用进行中的过渡态 */
.skill-trace.pending { border-left-color: var(--accent-vermilion); }
.skill-trace-dot.running {
  background: var(--accent-vermilion);
  animation: tracePulse 1s infinite ease-in-out;
}
.skill-trace-summary.running { color: var(--accent-vermilion); }
@keyframes tracePulse { 0%,100% { opacity: .35; } 50% { opacity: 1; } }

/* 左栏历史会话列表 */
.conv-list { flex: 1; overflow-y: auto; padding: 8px 0; }
.conv-list-title {
  font-size: 11px; color: var(--text-tertiary); letter-spacing: .18em;
  padding: 8px 16px 6px; font-weight: 600;
}
.conv-item {
  display: flex; align-items: center; gap: 8px;
  padding: 9px 16px; cursor: pointer; transition: background .15s;
  border-left: 2px solid transparent;
}
.conv-item:hover { background: var(--bg-secondary); }
.conv-item:hover .conv-del { opacity: 1; }
.conv-item.active { background: var(--bg-secondary); border-left-color: var(--accent-vermilion); }
.conv-item-main { flex: 1; min-width: 0; }
.conv-item-title {
  font-size: 13px; color: var(--text-primary); font-weight: 500;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.conv-item-time { font-size: 11px; color: var(--text-tertiary); margin-top: 2px; }
.conv-del {
  opacity: 0; flex-shrink: 0; border: none; background: none; cursor: pointer;
  color: var(--text-tertiary); font-size: 18px; line-height: 1; padding: 0 2px;
  transition: color .15s, opacity .15s;
}
.conv-del:hover { color: var(--accent-vermilion); }
</style>
