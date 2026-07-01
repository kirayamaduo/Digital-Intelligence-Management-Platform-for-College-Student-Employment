<template>
  <div class="profile-page">
    <!-- 顶部：身份 + 动态画像摘要（非固定字段清单） -->
    <div class="identity-bar card">
      <div class="identity-main">
        <UserAvatar :src="user?.avatar" :name="user?.nickname || user?.username" :size="64" />
        <div class="identity-text">
          <div class="identity-name">{{ user?.nickname || user?.username || '同学' }}</div>
          <div class="identity-sub muted">
            <template v-if="personaLoaded && persona.portrait_summary">{{ persona.portrait_summary }}</template>
            <template v-else-if="user?.target_position">{{ user?.target_position }}<span v-if="user?.target_city"> · {{ user?.target_city }}</span></template>
            <template v-else>给自己贴标签，画像会从资料与使用中自然生长</template>
          </div>
        </div>
      </div>
      <div class="identity-meta">
        <template v-if="personaLoaded && (persona.manual_tags?.length || persona.system_traits?.length)">
          <div class="meta-badge main"><strong>{{ persona.manual_tags?.length || 0 }}</strong><span>自贴</span></div>
          <div class="meta-badge"><strong>{{ persona.system_traits?.length || 0 }}</strong><span>系统识别</span></div>
        </template>
        <template v-else>
          <div class="ring ring-sm" :style="ringStyle"><span>{{ completeness }}%</span></div>
          <div class="identity-progress-tip muted">{{ completenessTip }}</div>
        </template>
      </div>
    </div>

    <!-- 分区标签 -->
    <div class="tabs">
      <button
        v-for="t in tabs"
        :key="t.key"
        class="tab"
        :class="{ active: activeTab === t.key }"
        @click="switchTab(t.key)"
      >{{ t.label }}</button>
    </div>

    <!-- ========== 我的画像：动态特质星图 ========== -->
    <section v-show="activeTab === 'persona'" class="tab-panel">
      <PersonaConstellation
        :persona="persona"
        :loaded="personaLoaded"
        @go-basic="activeTab = 'basic'"
        @go-ask="goAsk"
        @go-home="router.push('/home')"
        @updated="onPersonaUpdated"
      />
    </section>

    <!-- ========== 基本资料 ========== -->
    <section v-show="activeTab === 'basic'" class="tab-panel">
      <div class="grid-2">
        <!-- 编辑表单 -->
        <div class="card">
          <div class="card-header"><span class="card-title">基本资料</span></div>
          <div class="form-group">
            <label class="form-label">头像</label>
            <div class="row" style="align-items:center;gap:14px;">
              <UserAvatar :src="user?.avatar" :name="user?.nickname || user?.username" :size="64" />
              <div>
                <input ref="avatarInput" type="file" accept="image/png,image/jpeg,image/gif,image/webp" style="display:none;" @change="onAvatarChange" />
                <button type="button" class="btn btn-sm" :disabled="avatarUploading" @click="avatarInput?.click()">
                  {{ avatarUploading ? '上传中…' : '更换头像' }}
                </button>
                <p class="muted" style="font-size:12px;margin-top:6px;">支持 PNG/JPG/GIF/WEBP，最大 8MB</p>
              </div>
            </div>
            <p v-if="avatarMsg" :style="{ color: avatarOk ? 'var(--success)' : 'var(--danger)' }" style="font-size:13px;margin-top:8px;">{{ avatarMsg }}</p>
          </div>
          <hr class="divider" />
          <form @submit.prevent="save">
            <div class="form-group">
              <label class="form-label">昵称</label>
              <input v-model.trim="form.nickname" class="form-input" placeholder="请输入昵称" maxlength="20" />
            </div>
            <div class="form-group">
              <label class="form-label">专业方向</label>
              <input v-model.trim="form.major" class="form-input" list="majorList" placeholder="如：计算机科学与技术" maxlength="40" />
              <datalist id="majorList"><option v-for="m in majorOptions" :key="m" :value="m" /></datalist>
            </div>
            <div class="form-group">
              <label class="form-label">意向城市</label>
              <input v-model.trim="form.target_city" class="form-input" list="cityList" placeholder="如：成都" maxlength="20" />
              <datalist id="cityList"><option v-for="c in cityOptions" :key="c" :value="c" /></datalist>
            </div>
            <div class="form-group">
              <label class="form-label">当前阶段</label>
              <select v-model="form.current_stage" class="form-input">
                <option value="">请选择</option>
                <option>在校 · 实习中</option>
                <option>应届 · 求职中</option>
                <option>考研 · 备考中</option>
                <option>已就业</option>
              </select>
            </div>
            <div class="form-group">
              <label class="form-label">目标岗位</label>
              <input v-model.trim="form.target_position" class="form-input" list="positionList" placeholder="如：前端开发工程师" maxlength="40" />
              <datalist id="positionList"><option v-for="p in positionOptions" :key="p" :value="p" /></datalist>
            </div>
            <div class="form-group">
              <label class="form-label">技能关键词</label>
              <div class="chip-input" @click="skillInputEl?.focus()">
                <span v-for="(s, i) in form.skills" :key="s + i" class="chip">
                  {{ s }}<button type="button" class="chip-x" @click.stop="removeSkill(i)" aria-label="移除">×</button>
                </span>
                <input
                  ref="skillInputEl"
                  v-model="skillDraft"
                  class="chip-field"
                  :placeholder="form.skills.length ? '' : '输入技能后回车，如 Vue、Python'"
                  @compositionstart="skillComposing = true"
                  @compositionend="skillComposing = false"
                  @keydown.enter.prevent="commitSkill"
                  @keydown="onSkillKeydown"
                  @blur="commitSkill"
                />
              </div>
              <p class="muted" style="font-size:12px;margin-top:6px;">回车或逗号分隔添加，最多 20 个。技能越具体，AI 越懂你。</p>
            </div>
            <div class="row" style="justify-content:flex-end;align-items:center;gap:10px;">
              <span v-if="saved" style="color:var(--success);font-size:13px;margin-right:auto;">✓ 已保存</span>
              <span v-else-if="dirty" style="color:var(--warning);font-size:13px;margin-right:auto;">有未保存的修改</span>
              <span v-if="saveErr" style="color:var(--danger);font-size:13px;margin-right:auto;">{{ saveErr }}</span>
              <button type="button" class="btn" @click="reset" :disabled="!dirty || loading">重置</button>
              <button type="submit" class="btn btn-primary" :disabled="loading || !dirty">{{ loading ? '保存中…' : '保存画像' }}</button>
            </div>
          </form>
        </div>

        <!-- 完整度引导 -->
        <div>
          <div class="card">
            <div class="card-header"><span class="card-title">基础资料完整度</span></div>
            <div class="row" style="align-items:center;gap:16px;margin-bottom:8px;">
              <div class="ring ring-lg" :style="ringStyleLive"><span>{{ liveCompleteness }}%</span></div>
              <p class="muted" style="flex:1;line-height:1.7;">通用资料是画像的「种子」。系统还会从你的使用中<strong>自动长出</strong>更多特质，每人数量与类别并不相同。</p>
            </div>
            <hr class="divider" />
            <div class="check-list">
              <div v-for="item in liveChecklist" :key="item.key" class="check-item" :class="{ done: item.ratio >= 1 }">
                <span class="check-mark">{{ item.ratio >= 1 ? '✓' : '○' }}</span>
                <div class="check-body">
                  <div class="check-head">
                    <span class="check-label">{{ item.label }}</span>
                    <span class="check-weight muted">+{{ item.weight }}</span>
                  </div>
                  <div class="check-benefit muted">{{ item.benefit }}</div>
                </div>
              </div>
            </div>
            <hr class="divider" />
            <button type="button" class="btn btn-text btn-sm" @click="replayOnboarding">重新查看新手指引</button>
          </div>
        </div>
      </div>
    </section>

    <!-- ========== 隐私与账户 ========== -->
    <section v-show="activeTab === 'privacy'" class="tab-panel">
      <!-- 我的数据（脱敏总览） -->
      <div class="card">
        <div class="card-header">
          <span class="card-title">我的数据</span>
          <label class="switch-label">
            <input type="checkbox" v-model="snapshotMasked" @change="fetchSnapshot" /> 脱敏显示
          </label>
        </div>
        <p class="muted" style="margin-bottom:16px;">平台仅采集与就业服务相关的必要数据。以下为当前存储在你账号下的数据概览。</p>
        <div v-if="snapshot" class="snapshot">
          <div class="snap-block">
            <div class="snap-title">账户信息</div>
            <div class="snap-row"><span class="muted">用户名</span><span>{{ snapshot.account.username }}</span></div>
            <div class="snap-row"><span class="muted">邮箱</span><span>{{ snapshot.account.email }}</span></div>
            <div class="snap-row"><span class="muted">昵称</span><span>{{ snapshot.account.nickname || '未设置' }}</span></div>
            <div class="snap-row"><span class="muted">注册时间</span><span>{{ formatTime(snapshot.account.created_at) || '—' }}</span></div>
          </div>
          <div class="snap-block">
            <div class="snap-title">数据统计</div>
            <div class="snap-row"><span class="muted">画像标签</span><span>{{ snapshot.counts.persona_tags }}</span></div>
            <div class="snap-row"><span class="muted">行为信号</span><span>{{ snapshot.counts.behavior_events }}</span></div>
            <div class="snap-row"><span class="muted">登录记录</span><span>{{ snapshot.counts.login_logs }}</span></div>
            <div class="snap-row"><span class="muted">采集申请</span><span>{{ snapshot.counts.crawl_requests }}</span></div>
            <div class="snap-row"><span class="muted">意见反馈</span><span>{{ snapshot.counts.feedbacks }}</span></div>
          </div>
        </div>
        <p v-else class="muted">加载中…</p>
      </div>

      <div class="grid-2">
        <!-- 修改密码 -->
        <div class="card">
          <div class="card-header"><span class="card-title">修改密码</span></div>
          <div class="form-group">
            <label class="form-label">原密码</label>
            <input v-model="pwd.old" type="password" class="form-input" placeholder="请输入原密码" autocomplete="current-password" />
          </div>
          <div class="form-group">
            <label class="form-label">新密码</label>
            <input v-model="pwd.new1" type="password" class="form-input" placeholder="至少 6 位" autocomplete="new-password" />
          </div>
          <div class="form-group">
            <label class="form-label">确认新密码</label>
            <input v-model="pwd.new2" type="password" class="form-input" placeholder="再次输入新密码" autocomplete="new-password" />
          </div>
          <div class="row" style="justify-content:flex-end;align-items:center;gap:10px;">
            <span v-if="pwdMsg" :style="{ color: pwdOk ? 'var(--success)' : 'var(--danger)' }" style="font-size:13px;margin-right:auto;">{{ pwdMsg }}</span>
            <button class="btn btn-primary btn-sm" :disabled="pwdLoading" @click="changePassword">{{ pwdLoading ? '提交中…' : '修改密码' }}</button>
          </div>
        </div>

        <!-- 更换邮箱 -->
        <div class="card">
          <div class="card-header"><span class="card-title">更换邮箱</span></div>
          <div class="form-group">
            <label class="form-label">当前邮箱</label>
            <input class="form-input" :value="maskedEmail" disabled />
          </div>
          <div class="form-group">
            <label class="form-label">新邮箱</label>
            <input v-model.trim="emailForm.email" type="email" class="form-input" placeholder="new@example.com" />
          </div>
          <div class="form-group">
            <label class="form-label">验证码</label>
            <div class="row" style="flex-wrap:nowrap;gap:8px;">
              <input v-model.trim="emailForm.code" class="form-input" placeholder="6 位验证码" maxlength="6" />
              <button class="btn btn-sm" :disabled="emailCodeCd > 0 || emailCodeLoading" @click="sendEmailCode">
                {{ emailCodeCd > 0 ? emailCodeCd + 's' : (emailCodeLoading ? '发送中' : '获取验证码') }}
              </button>
            </div>
          </div>
          <div class="row" style="justify-content:flex-end;align-items:center;gap:10px;">
            <span v-if="emailMsg" :style="{ color: emailOk ? 'var(--success)' : 'var(--danger)' }" style="font-size:13px;margin-right:auto;">{{ emailMsg }}</span>
            <button class="btn btn-primary btn-sm" :disabled="emailLoading" @click="changeEmail">{{ emailLoading ? '提交中…' : '确认更换' }}</button>
          </div>
        </div>
      </div>

      <!-- 登录记录 -->
      <div class="card">
        <div class="card-header"><span class="card-title">登录记录</span></div>
        <table class="data-table" v-if="loginLogs.length">
          <thead><tr><th>时间</th><th>IP</th><th>设备</th></tr></thead>
          <tbody>
            <tr v-for="l in loginLogs" :key="l.id">
              <td>{{ formatTime(l.login_time) }}</td>
              <td>{{ l.ip_address || '—' }}</td>
              <td style="max-width:280px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{{ l.user_agent || '—' }}</td>
            </tr>
          </tbody>
        </table>
        <p v-else class="muted">暂无登录记录。</p>
      </div>

      <!-- 危险操作 -->
      <div class="card danger-card">
        <div class="card-header"><span class="card-title">隐私与数据处理</span></div>
        <div class="danger-row">
          <div>
            <div class="danger-title">清除 AI 画像数据</div>
            <div class="muted" style="font-size:13px;">删除由行为生成的画像标签、行为信号与画像向量。基本资料保留，画像会在你继续使用后重新积累。</div>
          </div>
          <button class="btn btn-danger btn-sm" :disabled="eraseLoading" @click="erasePersona">{{ eraseLoading ? '处理中…' : '清除画像数据' }}</button>
        </div>
        <hr class="divider" />
        <div class="danger-row">
          <div>
            <div class="danger-title">申请删除全部数据 / 注销账号</div>
            <div class="muted" style="font-size:13px;">提交后由管理员人工处理，将删除你的账号与全部相关数据。</div>
            <input v-model.trim="erasureReason" class="form-input" style="margin-top:10px;max-width:420px;" placeholder="申请事由（可选）" maxlength="200" />
          </div>
          <button class="btn btn-danger btn-sm" :disabled="erasureLoading" @click="requestErasure">{{ erasureLoading ? '提交中…' : '提交申请' }}</button>
        </div>
        <p v-if="privacyMsg" :style="{ color: privacyOk ? 'var(--success)' : 'var(--danger)' }" style="font-size:13px;margin-top:12px;">{{ privacyMsg }}</p>
      </div>
    </section>

    <!-- ========== 帮助与反馈 ========== -->
    <section v-show="activeTab === 'help'" class="tab-panel">
      <div class="card">
        <div class="card-header"><span class="card-title">意见反馈</span></div>
        <textarea v-model="feedbackText" class="form-input" rows="3" placeholder="使用中遇到的问题或改进建议…"></textarea>
        <div class="row" style="justify-content:flex-end;margin-top:8px;">
          <button class="btn btn-sm btn-primary" @click="submitFeedback" :disabled="feedbackLoading">
            {{ feedbackLoading ? '提交中…' : '提交反馈' }}
          </button>
        </div>
        <p v-if="feedbackMsg" :style="{ color: feedbackOk ? 'var(--success)' : 'var(--danger)' }" style="font-size:13px;">{{ feedbackMsg }}</p>
      </div>

      <div class="card">
        <div class="card-header"><span class="card-title">申请采集网站</span></div>
        <p class="muted" style="font-size:13px;margin-bottom:10px;">提交公开网址，资料查询员受控抓取；也可在讨论区 @资料查询员 发起。</p>
        <div class="row" style="flex-wrap:nowrap;">
          <input v-model.trim="crawlUrl" class="form-input" style="flex:2;" placeholder="https://example.com/jobs" />
          <input v-model.trim="crawlReason" class="form-input" style="flex:1;" placeholder="用途（可选）" />
          <button class="btn btn-primary btn-sm" @click="submitCrawl" :disabled="crawlLoading">{{ crawlLoading ? '…' : '申请' }}</button>
        </div>
        <p v-if="crawlMsg" :style="{ color: crawlOk ? 'var(--success)' : 'var(--danger)' }" style="font-size:13px;margin-top:8px;">{{ crawlMsg }}</p>
        <table class="data-table" v-if="crawlRequests.length" style="margin-top:12px;">
          <thead><tr><th>网址</th><th>状态</th></tr></thead>
          <tbody>
            <tr v-for="r in crawlRequests" :key="r.id">
              <td style="max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{{ r.url }}</td>
              <td><span class="tag" :class="crawlTagClass(r.status)">{{ crawlStatusText(r.status) }}</span></td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { storeToRefs } from 'pinia'
import { authApi } from '../../api/auth'
import api from '../../api'
import { useAuthStore } from '../../stores/auth'
import UserAvatar from '../../components/UserAvatar.vue'
import PersonaConstellation from '../../components/PersonaConstellation.vue'
import { completenessChecklist, computeCompleteness, nextProfileTip } from '../../utils/profile'

const authStore = useAuthStore()
const router = useRouter()
const { user } = storeToRefs(authStore)

type TabKey = 'persona' | 'basic' | 'privacy' | 'help'
const tabs: { key: TabKey; label: string }[] = [
  { key: 'persona', label: '我的画像' },
  { key: 'basic', label: '基本资料' },
  { key: 'privacy', label: '隐私与账户' },
  { key: 'help', label: '帮助与反馈' },
]
const activeTab = ref<TabKey>('persona')

const majorOptions = ['计算机科学与技术', '软件工程', '人工智能', '数据科学与大数据技术', '电子信息工程', '通信工程', '自动化', '信息管理与信息系统', '网络工程', '数学与应用数学', '统计学', '电子商务']
const cityOptions = ['成都', '重庆', '北京', '上海', '深圳', '广州', '杭州', '武汉', '西安', '南京', '苏州', '长沙']
const positionOptions = ['前端开发工程师', '后端开发工程师', 'Java开发工程师', '算法工程师', '数据分析师', '数据挖掘工程师', '产品经理', 'AI产品经理', '测试工程师', '运维工程师', 'UI设计师', '运营']

// ---------- 基本资料表单 ----------
const loading = ref(false)
const saved = ref(false)
const saveErr = ref('')
const avatarInput = ref<HTMLInputElement>()
const avatarUploading = ref(false)
const avatarMsg = ref('')
const avatarOk = ref(false)
const form = reactive<{ nickname: string; major: string; target_city: string; current_stage: string; target_position: string; skills: string[] }>({
  nickname: '', major: '', target_city: '', current_stage: '', target_position: '', skills: [],
})
const skillInputEl = ref<HTMLInputElement>()
const skillDraft = ref('')
const skillComposing = ref(false)

function snapshotForm() {
  return JSON.stringify({ ...form, skills: [...form.skills] })
}
const original = ref('')
const dirty = computed(() => snapshotForm() !== original.value)

const liveUser = computed(() => ({
  nickname: form.nickname,
  username: user.value?.username,
  major: form.major,
  target_city: form.target_city,
  current_stage: form.current_stage,
  target_position: form.target_position,
  skills: form.skills,
}))
const liveChecklist = computed(() => completenessChecklist(liveUser.value))
const liveCompleteness = computed(() => computeCompleteness(liveUser.value))
const completeness = computed(() => computeCompleteness(user.value))
const completenessTip = computed(() => nextProfileTip(user.value))

function ringGradient(pct: number) {
  const color = pct >= 80 ? 'var(--success)' : pct >= 50 ? 'var(--accent-gold)' : 'var(--accent-vermilion)'
  return `conic-gradient(${color} ${pct * 3.6}deg, var(--bg-tertiary) ${pct * 3.6}deg)`
}
const ringStyle = computed(() => ({ background: ringGradient(completeness.value) }))
const ringStyleLive = computed(() => ({ background: ringGradient(liveCompleteness.value) }))

function reset() {
  const u: any = user.value || {}
  form.nickname = u.nickname || ''
  form.major = u.major || ''
  form.target_city = u.target_city || ''
  form.current_stage = u.current_stage || ''
  form.target_position = u.target_position || ''
  form.skills = Array.isArray(u.skills) ? [...u.skills] : []
  skillDraft.value = ''
  original.value = snapshotForm()
  saveErr.value = ''
}

function commitSkill() {
  const raw = skillDraft.value.trim().replace(/[，,]$/, '').trim()
  if (!raw) { skillDraft.value = ''; return }
  const exists = form.skills.some(s => s.toLowerCase() === raw.toLowerCase())
  if (!exists && form.skills.length < 20) form.skills.push(raw)
  skillDraft.value = ''
}
function onSkillKeydown(e: KeyboardEvent) {
  if (e.key === ',' || e.key === '，') { e.preventDefault(); commitSkill() }
  else if (
    e.key === 'Backspace'
    && !e.isComposing
    && !skillComposing.value
    && !skillDraft.value
    && form.skills.length
  ) {
    form.skills.pop()
  }
}
function removeSkill(i: number) { form.skills.splice(i, 1) }

async function save() {
  commitSkill()
  loading.value = true
  saved.value = false
  saveErr.value = ''
  try {
    const res: any = await authApi.updateProfile({
      nickname: form.nickname,
      major: form.major,
      target_city: form.target_city,
      current_stage: form.current_stage,
      target_position: form.target_position,
      skills: form.skills,
    })
    if (res.code !== 200) throw new Error(res.message || '保存失败')
    await authStore.fetchProfile()
    original.value = snapshotForm()
    saved.value = true
    fetchPersona()
    setTimeout(() => (saved.value = false), 2500)
  } catch (e: any) {
    saveErr.value = e?.message || '保存失败，请稍后再试'
  } finally {
    loading.value = false
  }
}

async function onAvatarChange(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (file.size > 8 * 1024 * 1024) {
    avatarOk.value = false
    avatarMsg.value = '图片过大（上限 8MB）'
    return
  }
  avatarUploading.value = true
  avatarMsg.value = ''
  try {
    const res: any = await authApi.uploadAvatar(file)
    if (res.code !== 200) throw new Error(res.message)
    await authStore.fetchProfile()
    avatarOk.value = true
    avatarMsg.value = '头像已更新'
    setTimeout(() => (avatarMsg.value = ''), 2500)
  } catch (e: any) {
    avatarOk.value = false
    avatarMsg.value = e?.message || '上传失败'
  } finally {
    avatarUploading.value = false
  }
}

function replayOnboarding() {
  const id = user.value?.id
  if (id) localStorage.removeItem(`onboarding_done_${id}`)
  sessionStorage.setItem('force_onboarding', '1')
  router.push('/home')
}

// ---------- 我的画像 ----------
const persona = ref<any>({})
const personaLoaded = ref(false)

function onPersonaUpdated(next: Record<string, any>) {
  persona.value = next
}

async function fetchPersona() {
  try {
    const res: any = await authApi.getMyPersona()
    persona.value = res.data || {}
  } catch { persona.value = {} }
  finally { personaLoaded.value = true }
}

function goAsk() { router.push('/agents') }

// ---------- 隐私与账户 ----------
const snapshot = ref<any>(null)
const snapshotMasked = ref(true)
const maskedEmail = computed(() => snapshot.value?.account?.email || (user.value?.email || ''))

async function fetchSnapshot() {
  try {
    const res: any = await authApi.getDataSnapshot(snapshotMasked.value)
    snapshot.value = res.data || null
  } catch { snapshot.value = null }
}

const loginLogs = ref<any[]>([])
async function fetchLoginLogs() {
  try { const res: any = await authApi.getLoginLogs(); loginLogs.value = res.data || [] }
  catch { loginLogs.value = [] }
}

const pwd = reactive({ old: '', new1: '', new2: '' })
const pwdMsg = ref(''); const pwdOk = ref(false); const pwdLoading = ref(false)
async function changePassword() {
  pwdMsg.value = ''
  if (!pwd.old || !pwd.new1) { pwdOk.value = false; pwdMsg.value = '请填写完整'; return }
  if (pwd.new1.length < 6) { pwdOk.value = false; pwdMsg.value = '新密码至少 6 位'; return }
  if (pwd.new1 !== pwd.new2) { pwdOk.value = false; pwdMsg.value = '两次输入的新密码不一致'; return }
  pwdLoading.value = true
  try {
    const res: any = await authApi.changePassword({ old_password: pwd.old, new_password: pwd.new1 })
    pwdOk.value = res.code === 200
    pwdMsg.value = res.message || (res.code === 200 ? '密码已修改' : '修改失败')
    if (res.code === 200) { pwd.old = ''; pwd.new1 = ''; pwd.new2 = '' }
  } catch (e: any) { pwdOk.value = false; pwdMsg.value = e?.message || '修改失败' }
  finally { pwdLoading.value = false }
}

const emailForm = reactive({ email: '', code: '' })
const emailMsg = ref(''); const emailOk = ref(false); const emailLoading = ref(false)
const emailCodeLoading = ref(false); const emailCodeCd = ref(0)
let emailCdTimer: number | undefined
async function sendEmailCode() {
  emailMsg.value = ''
  if (!emailForm.email || !/^[^@]+@[^@]+\.[^@]+$/.test(emailForm.email)) { emailOk.value = false; emailMsg.value = '请输入有效的新邮箱'; return }
  emailCodeLoading.value = true
  try {
    const res: any = await authApi.sendEmailChangeCode(emailForm.email)
    emailOk.value = res.code === 200
    emailMsg.value = res.message || ''
    if (res.code === 200) {
      emailCodeCd.value = 60
      emailCdTimer = window.setInterval(() => { if (--emailCodeCd.value <= 0) window.clearInterval(emailCdTimer) }, 1000)
    }
  } catch (e: any) { emailOk.value = false; emailMsg.value = e?.message || '发送失败' }
  finally { emailCodeLoading.value = false }
}
async function changeEmail() {
  emailMsg.value = ''
  if (!emailForm.email || !emailForm.code) { emailOk.value = false; emailMsg.value = '请填写新邮箱与验证码'; return }
  emailLoading.value = true
  try {
    const res: any = await authApi.changeEmail({ email: emailForm.email, code: emailForm.code })
    emailOk.value = res.code === 200
    emailMsg.value = res.message || ''
    if (res.code === 200) {
      await authStore.fetchProfile()
      emailForm.email = ''; emailForm.code = ''
      fetchSnapshot()
    }
  } catch (e: any) { emailOk.value = false; emailMsg.value = e?.message || '更换失败' }
  finally { emailLoading.value = false }
}

const eraseLoading = ref(false)
const erasureReason = ref('')
const erasureLoading = ref(false)
const privacyMsg = ref(''); const privacyOk = ref(false)
async function erasePersona() {
  if (!window.confirm('确定清除 AI 画像数据吗？此操作会删除画像标签与行为信号，不可撤销（基本资料保留）。')) return
  eraseLoading.value = true
  privacyMsg.value = ''
  try {
    const res: any = await authApi.erasePersona()
    privacyOk.value = res.code === 200
    privacyMsg.value = res.message || '已清除'
    await fetchPersona()
    await fetchSnapshot()
  } catch (e: any) { privacyOk.value = false; privacyMsg.value = e?.message || '操作失败' }
  finally { eraseLoading.value = false }
}
async function requestErasure() {
  if (!window.confirm('确定提交“删除全部数据/注销账号”申请吗？管理员处理后账号将不可恢复。')) return
  erasureLoading.value = true
  privacyMsg.value = ''
  try {
    const res: any = await authApi.requestErasure(erasureReason.value)
    privacyOk.value = res.code === 200
    privacyMsg.value = res.message || '申请已提交'
    erasureReason.value = ''
  } catch (e: any) { privacyOk.value = false; privacyMsg.value = e?.message || '提交失败' }
  finally { erasureLoading.value = false }
}

// ---------- 帮助与反馈 ----------
const feedbackText = ref('')
const feedbackMsg = ref(''); const feedbackOk = ref(false); const feedbackLoading = ref(false)
async function submitFeedback() {
  if (!feedbackText.value.trim() || feedbackLoading.value) return
  feedbackLoading.value = true
  feedbackMsg.value = ''
  try {
    const res: any = await api.post('/api/v1/portal/feedback', { content: feedbackText.value.trim() })
    if (res.code !== 200) throw new Error(res.message)
    feedbackOk.value = true
    feedbackMsg.value = res.message || '感谢反馈'
    feedbackText.value = ''
  } catch (e: any) {
    feedbackOk.value = false
    feedbackMsg.value = e?.message || '提交失败'
  } finally { feedbackLoading.value = false }
}

const crawlUrl = ref(''); const crawlReason = ref('')
const crawlMsg = ref(''); const crawlOk = ref(false); const crawlLoading = ref(false)
const crawlRequests = ref<any[]>([])
async function fetchCrawl() {
  try { const res: any = await api.get('/api/v1/portal/crawl-requests'); crawlRequests.value = res.data || [] }
  catch { crawlRequests.value = [] }
}
function crawlStatusText(s: string) {
  return ({ pending: '待审核', approved: '已通过', rejected: '已拒绝', running: '采集中', done: '已完成', failed: '失败' } as any)[s] || s
}
function crawlTagClass(s: string) {
  if (s === 'done') return 'tag-success'
  if (s === 'rejected' || s === 'failed') return 'tag-danger'
  if (s === 'pending') return 'tag-warning'
  return 'tag-info'
}
async function submitCrawl() {
  if (!crawlUrl.value.trim() || crawlLoading.value) return
  crawlLoading.value = true
  crawlMsg.value = ''
  try {
    const res: any = await api.post('/api/v1/portal/crawl-requests', {
      url: crawlUrl.value.trim(), reason: crawlReason.value.trim(), origin: 'profile',
    })
    const d = res.data || {}
    crawlOk.value = ['done', 'approved', 'pending'].includes(d.status)
    crawlMsg.value = d.result_summary || d.risk_note || '已提交'
    crawlUrl.value = ''
    crawlReason.value = ''
    fetchCrawl()
  } catch { crawlOk.value = false; crawlMsg.value = '提交失败' }
  finally { crawlLoading.value = false }
}

// ---------- 通用 ----------
function formatTime(t: string) {
  if (!t) return ''
  const d = new Date(t)
  return Number.isNaN(d.getTime()) ? t : d.toLocaleString('zh-CN', { hour12: false, year: '2-digit', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

const loadedTabs = new Set<TabKey>()
function switchTab(key: TabKey) {
  activeTab.value = key
  if (loadedTabs.has(key)) return
  loadedTabs.add(key)
  if (key === 'privacy') { fetchSnapshot(); fetchLoginLogs() }
  else if (key === 'help') { fetchCrawl() }
}

onMounted(async () => {
  if (!user.value) await authStore.fetchProfile()
  reset()
  loadedTabs.add('persona')
  fetchPersona()
})
</script>

<style scoped>
.profile-page { display: flex; flex-direction: column; gap: 20px; }

/* 身份卡 */
.identity-bar { display: flex; justify-content: space-between; align-items: center; gap: 20px; flex-wrap: wrap; }
.identity-main { display: flex; align-items: center; gap: 16px; }
.identity-name { font-family: var(--font-serif); font-size: 20px; font-weight: 600; }
.identity-sub { font-size: 13px; margin-top: 4px; }
.identity-meta { display: flex; align-items: center; gap: 14px; }
.meta-badge { display: flex; flex-direction: column; align-items: center; min-width: 56px; padding: 8px 12px; border: 1px solid var(--border-light); background: var(--bg-secondary); }
.meta-badge.main { border-color: rgba(194,59,34,.35); background: rgba(194,59,34,.06); }
.meta-badge strong { font-family: var(--font-serif); font-size: 22px; color: var(--accent-vermilion); line-height: 1; }
.meta-badge.main strong { font-size: 26px; }
.meta-badge span { font-size: 11px; color: var(--text-tertiary); margin-top: 3px; letter-spacing: .06em; }
.ring-sm { width: 48px; height: 48px; }
.ring-sm span { font-size: 12px; }
.identity-progress-tip { font-size: 12px; max-width: 200px; line-height: 1.6; }

/* 完整度圆环 */
.ring {
  width: 56px; height: 56px; border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  position: relative; flex-shrink: 0;
}
.ring::after {
  content: ''; position: absolute; inset: 6px; border-radius: 50%; background: var(--bg-card, #fff);
}
.ring span { position: relative; z-index: 1; font-family: var(--font-serif); font-size: 14px; font-weight: 600; }
.ring-lg { width: 76px; height: 76px; }
.ring-lg span { font-size: 18px; }

/* 标签页 */
.tabs { display: flex; gap: 4px; border-bottom: 1px solid var(--border-light); }
.tab {
  padding: 10px 20px; font-family: var(--font-serif); font-size: 14px; letter-spacing: .05em;
  color: var(--text-secondary); cursor: pointer; border: none; background: none;
  border-bottom: 2px solid transparent; margin-bottom: -1px;
}
.tab:hover { color: var(--text-primary); }
.tab.active { color: var(--accent-vermilion); border-bottom-color: var(--accent-vermilion); }
.tab-panel { display: flex; flex-direction: column; gap: 20px; }

.notice-banner {
  padding: 12px 16px; background: rgba(184,151,90,.1); border: 1px solid rgba(184,151,90,.28);
  color: var(--text-secondary); font-size: 13px; line-height: 1.7;
}

/* 画像指标 */
.stat-cards { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; }
.stat-mini { background: var(--bg-card, #fff); border: 1px solid var(--border-light); padding: 16px; text-align: center; }
.stat-mini-value { font-family: var(--font-serif); font-size: 26px; font-weight: 600; color: var(--text-primary); }
.stat-mini-value small { font-size: 14px; }
.stat-mini-label { font-size: 12px; color: var(--text-tertiary); margin-top: 4px; letter-spacing: .05em; }

/* 职业意向 */
.intent-list { display: flex; flex-direction: column; gap: 14px; }
.intent-row { display: flex; align-items: center; gap: 12px; }
.intent-label { width: 84px; flex-shrink: 0; font-size: 13px; }
.intent-value { font-weight: 600; }
.intent-conf { margin-left: auto; }
.conf-bar { display: inline-block; width: 60px; height: 5px; background: var(--bg-tertiary); border-radius: 3px; overflow: hidden; }
.conf-bar i { display: block; height: 100%; background: var(--accent-sage); }

/* 技能条 */
.skill-list { display: flex; flex-direction: column; gap: 12px; }
.skill-head { display: flex; justify-content: space-between; font-size: 13px; margin-bottom: 4px; }
.skill-name { font-weight: 600; }
.skill-score { color: var(--text-tertiary); font-family: var(--font-serif); }
.skill-track { height: 6px; background: var(--bg-tertiary); border-radius: 3px; overflow: hidden; }
.skill-track i { display: block; height: 100%; background: linear-gradient(90deg, var(--accent-gold), var(--accent-vermilion)); }

/* 标签云 */
.tag-cloud { display: flex; flex-wrap: wrap; gap: 10px 16px; align-items: center; line-height: 1.6; }
.cloud-tag { font-family: var(--font-serif); font-weight: 600; cursor: default; }

/* 行为事件 */
.event-list { display: flex; flex-direction: column; }
.event-row { display: flex; align-items: center; gap: 10px; padding: 10px 0; border-bottom: 1px solid var(--border-light); font-size: 13px; }
.event-row:last-child { border-bottom: none; }
.event-type { flex-shrink: 0; padding: 2px 8px; font-size: 12px; border: 1px solid var(--border-light); }
.event-type.done { color: var(--success); border-color: var(--success); }
.event-type.pending { color: var(--warning); border-color: var(--warning); }
.event-content { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text-secondary); }
.event-time { flex-shrink: 0; font-size: 12px; }

/* 完整度清单 */
.check-list { display: flex; flex-direction: column; gap: 14px; }
.check-item { display: flex; gap: 10px; }
.check-mark { flex-shrink: 0; width: 20px; height: 20px; line-height: 20px; text-align: center; color: var(--text-tertiary); border: 1px solid var(--border-light); border-radius: 50%; font-size: 12px; }
.check-item.done .check-mark { color: var(--bg-card, #fff); background: var(--success); border-color: var(--success); }
.check-body { flex: 1; }
.check-head { display: flex; justify-content: space-between; }
.check-label { font-weight: 600; font-size: 14px; }
.check-weight { font-size: 12px; }
.check-benefit { font-size: 12px; line-height: 1.6; margin-top: 2px; }

/* 技能 chip 输入 */
.chip-input {
  display: flex; flex-wrap: wrap; gap: 6px; align-items: center;
  min-height: 42px; padding: 7px 10px; border: 1px solid var(--border-color, #ddd);
  background: var(--bg-card, #fff); cursor: text;
}
.chip {
  display: inline-flex; align-items: center; gap: 4px; padding: 3px 6px 3px 10px;
  background: var(--bg-secondary); border: 1px solid var(--border-light); font-size: 13px;
}
.chip-x { border: none; background: none; cursor: pointer; color: var(--text-tertiary); font-size: 15px; line-height: 1; padding: 0 2px; }
.chip-x:hover { color: var(--danger); }
.chip-field { flex: 1; min-width: 120px; border: none; outline: none; background: transparent; font-size: 14px; color: var(--text-primary); }

/* 我的数据 */
.switch-label { font-size: 13px; color: var(--text-secondary); display: inline-flex; align-items: center; gap: 6px; cursor: pointer; }
.snapshot { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
.snap-title { font-family: var(--font-serif); font-weight: 600; font-size: 14px; margin-bottom: 10px; color: var(--text-secondary); }
.snap-row { display: flex; justify-content: space-between; padding: 7px 0; border-bottom: 1px solid var(--border-light); font-size: 14px; }
.snap-row span:first-child { font-size: 13px; }

/* 危险操作 */
.danger-card { border-color: rgba(194,59,34,.28); }
.danger-row { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; }
.danger-title { font-weight: 600; margin-bottom: 4px; }

@media (max-width: 768px) {
  .stat-cards { grid-template-columns: repeat(2, 1fr); }
  .snapshot { grid-template-columns: 1fr; gap: 16px; }
  .tabs { overflow-x: auto; }
  .tab { padding: 10px 14px; white-space: nowrap; }
}
</style>
