<template>
  <div>
    <!-- 选择数字员工 -->
    <div v-if="!current">
      <p class="toolbar-hint" style="margin-bottom:20px;">选择一位数字员工进入会话。数字员工通过受控技能访问平台数据，而非自由编造答案。</p>
      <div v-if="loadingList" class="empty-state">加载中…</div>
      <div v-else-if="!agents.length" class="empty-state">暂无可用的数字员工<br>请等待管理员在后台启用</div>
      <div v-else class="agent-grid">
        <div v-for="a in agents" :key="a.id" class="agent-card">
          <div class="agent-avatar">{{ (a.name || 'AI').slice(0,1) }}</div>
          <div class="row" style="justify-content:space-between;">
            <h3 style="margin:0;font-size:16px;">{{ a.name }}</h3>
            <span class="tag">{{ a.role_type }}</span>
          </div>
          <p style="margin:10px 0 14px;font-size:13px;">{{ shortPrompt(a.system_prompt) }}</p>
          <div class="muted" style="font-size:12px;margin-bottom:16px;">技能：{{ (a.skills || []).join('、') || '—' }}</div>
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
          <button class="btn btn-sm" style="margin-top:14px;width:100%;justify-content:center;" @click="current = null">切换数字员工</button>
        </div>
        <div style="flex:1;padding:14px 16px;">
          <div class="muted" style="font-size:12px;letter-spacing:0.05em;line-height:2;">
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
          <div v-if="!messages.length" class="empty-state">向数字员工提出你的第一个问题</div>
          <div v-for="(m, i) in messages" :key="i" class="msg-row" :style="{ textAlign: m.who === 'me' ? 'right' : 'left' }">
            <div class="msg-meta">
              <span v-if="m.who === 'agent'" style="color:var(--accent-sage);font-weight:600;">AI · {{ current.name }}</span>
              <span v-else>我</span>
            </div>
            <div class="msg-bubble" :class="m.who === 'me' ? 'me' : 'agent'">{{ m.text }}</div>
          </div>
          <div v-if="thinking" class="msg-row"><div class="msg-meta" style="color:var(--accent-sage);">AI · {{ current.name }}</div><div class="msg-bubble agent">思考中…</div></div>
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
import api from '../../api'

const agents = ref<any[]>([])
const loadingList = ref(false)
const current = ref<any>(null)
const messages = ref<{ who: 'me' | 'agent'; text: string }[]>([])
const input = ref('')
const thinking = ref(false)
const msgBox = ref<HTMLDivElement>()

function shortPrompt(p: string) {
  if (!p) return '专注于职业就业领域的智能助手。'
  return p.length > 60 ? p.slice(0, 60) + '…' : p
}

async function fetchAgents() {
  loadingList.value = true
  try {
    const res: any = await api.get('/api/v1/agents')
    agents.value = res.data || []
  } catch { agents.value = [] } finally { loadingList.value = false }
}

function enter(a: any) {
  current.value = a
  messages.value = []
  input.value = ''
}

function scrollBottom() {
  nextTick(() => { if (msgBox.value) msgBox.value.scrollTop = msgBox.value.scrollHeight })
}

async function send() {
  if (!input.value.trim() || thinking.value) return
  const q = input.value
  messages.value.push({ who: 'me', text: q })
  input.value = ''
  scrollBottom()
  thinking.value = true
  try {
    const res: any = await api.post(`/api/v1/agents/${current.value.id}/talk`, { message: q })
    if (res.code !== 200) throw new Error(res.message)
    messages.value.push({ who: 'agent', text: res.data?.reply || '（无回复）' })
  } catch (e: any) {
    messages.value.push({ who: 'agent', text: '抱歉，数字员工暂时无法回复，请稍后再试。' })
  } finally {
    thinking.value = false
    scrollBottom()
  }
}

onMounted(fetchAgents)
</script>
