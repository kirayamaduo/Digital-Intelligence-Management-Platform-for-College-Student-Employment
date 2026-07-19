<template>
  <div class="auth-wrap">
    <div class="auth-bg" aria-hidden="true">
      <NeuralCanvas
        variant="sphere"
        theme="light"
        interactive
        auto-rotate
        :show-labels="false"
        :density="1.15"
        :radius-scale="0.62"
      />
    </div>

    <div class="auth-card">
      <div class="auth-brand">
        <h1>智 绘 职 路</h1>
        <p>大学生求职全流程 AI 服务 · 求职工作台</p>
      </div>

      <div class="card">
        <div v-if="mode !== 'reset'" class="feed-tabs" style="margin-bottom:24px;">
          <button class="feed-tab" :class="{ active: mode === 'login' }" @click="switchMode('login')">登录</button>
          <button class="feed-tab" :class="{ active: mode === 'register' }" @click="switchMode('register')">注册</button>
        </div>
        <div v-else class="reset-head">
          <h3 class="reset-title">重置密码</h3>
          <p class="muted reset-sub">输入注册邮箱，验证后即可设置新密码</p>
        </div>

        <form @submit.prevent="submit">
          <!-- 登录 -->
          <template v-if="mode === 'login'">
            <div class="form-group">
              <label class="form-label">用户名</label>
              <input v-model="form.username" class="form-input" placeholder="请输入用户名" required />
            </div>
            <div class="form-group">
              <div class="label-row">
                <label class="form-label">密码</label>
                <a href="javascript:void(0)" class="forgot-link" @click="switchMode('reset')">忘记密码？</a>
              </div>
              <input v-model="form.password" class="form-input" type="password" placeholder="请输入密码" required />
            </div>
          </template>

          <!-- 注册 -->
          <template v-if="mode === 'register'">
            <div class="form-group">
              <label class="form-label">昵称</label>
              <input v-model="form.nickname" class="form-input" placeholder="请输入昵称" />
            </div>
            <div class="form-group">
              <label class="form-label">用户名</label>
              <input v-model="form.username" class="form-input" placeholder="请输入用户名" required />
            </div>
            <div class="form-group">
              <label class="form-label">邮箱</label>
              <input v-model="form.email" class="form-input" type="email" placeholder="name@example.com" required />
            </div>
            <div class="form-group">
              <label class="form-label">邮箱验证码</label>
              <div class="code-row">
                <input v-model="form.code" class="form-input" inputmode="numeric" maxlength="6" placeholder="请输入6位验证码" required />
                <button type="button" class="btn btn-secondary code-btn" :disabled="countdown > 0 || sending" @click="sendCode('register')">
                  {{ countdown > 0 ? `${countdown}s 后重发` : (sending ? '发送中…' : '获取验证码') }}
                </button>
              </div>
            </div>
            <div class="form-group">
              <label class="form-label">密码</label>
              <input v-model="form.password" class="form-input" type="password" placeholder="至少 6 位" required />
            </div>
          </template>

          <!-- 忘记密码 -->
          <template v-if="mode === 'reset'">
            <div class="form-group">
              <label class="form-label">注册邮箱</label>
              <input v-model="form.email" class="form-input" type="email" placeholder="name@example.com" required />
            </div>
            <div class="form-group">
              <label class="form-label">邮箱验证码</label>
              <div class="code-row">
                <input v-model="form.code" class="form-input" inputmode="numeric" maxlength="6" placeholder="请输入6位验证码" required />
                <button type="button" class="btn btn-secondary code-btn" :disabled="countdown > 0 || sending" @click="sendCode('reset')">
                  {{ countdown > 0 ? `${countdown}s 后重发` : (sending ? '发送中…' : '获取验证码') }}
                </button>
              </div>
            </div>
            <div class="form-group">
              <label class="form-label">新密码</label>
              <input v-model="form.password" class="form-input" type="password" placeholder="至少 6 位" required />
            </div>
            <div class="form-group">
              <label class="form-label">确认新密码</label>
              <input v-model="form.password2" class="form-input" type="password" placeholder="再次输入新密码" required />
            </div>
          </template>

          <p v-if="notice" style="color:var(--success, #16a34a);font-size:13px;margin-bottom:12px;">{{ notice }}</p>
          <p v-if="error" style="color:var(--danger);font-size:13px;margin-bottom:12px;">{{ error }}</p>

          <button class="btn btn-primary" style="width:100%;justify-content:center;" type="submit" :disabled="loading">
            {{ submitLabel }}
          </button>
        </form>

        <p style="text-align:center;margin-top:16px;font-size:13px;" class="muted">
          <template v-if="mode === 'login'">初次使用？ <a href="javascript:void(0)" @click="switchMode('register')">注册账号</a></template>
          <template v-else-if="mode === 'register'">已有账号？ <a href="javascript:void(0)" @click="switchMode('login')">去登录</a></template>
          <template v-else><a href="javascript:void(0)" @click="switchMode('login')">← 返回登录</a></template>
        </p>
      </div>
    </div>

    <span class="auth-hint">拖拽旋转 · 滚轮缩放</span>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import { authApi } from '../../api/auth'
import { isValidEmail, parseApiError } from '../../utils/apiError'
import NeuralCanvas from '../../components/NeuralCanvas.vue'

const router = useRouter()
const authStore = useAuthStore()

type AuthMode = 'login' | 'register' | 'reset'
const mode = ref<AuthMode>('login')
const loading = ref(false)
const sending = ref(false)
const error = ref('')
const notice = ref('')
const countdown = ref(0)
let timer: number | undefined
const form = reactive({ username: '', email: '', password: '', password2: '', nickname: '', code: '' })

const submitLabel = computed(() => {
  if (loading.value) return '处理中…'
  if (mode.value === 'register') return '注 册'
  if (mode.value === 'reset') return '确认重置'
  return '登 录'
})

function clearMessages() {
  error.value = ''
  notice.value = ''
}

function switchMode(next: AuthMode) {
  mode.value = next
  clearMessages()
  form.code = ''
  if (next === 'login') {
    form.password = ''
    form.password2 = ''
  }
  if (next === 'reset') {
    form.password = ''
    form.password2 = ''
  }
}

function startCountdown(seconds = 60) {
  if (timer) window.clearInterval(timer)
  countdown.value = seconds
  timer = window.setInterval(() => {
    countdown.value -= 1
    if (countdown.value <= 0) {
      window.clearInterval(timer)
      timer = undefined
    }
  }, 1000)
}

async function sendCode(purpose: 'register' | 'reset') {
  clearMessages()
  if (!isValidEmail(form.email)) {
    error.value = '请输入有效的邮箱地址（不可含连续点号或缺少域名）'
    return
  }
  sending.value = true
  try {
    const res: any = purpose === 'reset'
      ? await authApi.sendResetCode(form.email.trim())
      : await authApi.sendEmailCode(form.email.trim())
    if (res.code !== 200) throw new Error(res.message || '验证码发送失败')
    notice.value = res.message || '验证码已发送，请查收邮箱'
    startCountdown(60)
  } catch (e: unknown) {
    error.value = parseApiError(e, '验证码发送失败，请稍后重试')
  } finally {
    sending.value = false
  }
}

async function submit() {
  clearMessages()
  if (mode.value === 'register') {
    if (!isValidEmail(form.email)) {
      error.value = '请输入有效的邮箱地址（不可含连续点号或缺少域名）'
      return
    }
    if (!form.code.trim()) {
      error.value = '请输入邮箱验证码'
      return
    }
    if (form.password.length < 6) {
      error.value = '密码至少 6 位'
      return
    }
  }
  if (mode.value === 'reset') {
    if (!isValidEmail(form.email)) {
      error.value = '请输入有效的邮箱地址（不可含连续点号或缺少域名）'
      return
    }
    if (!form.code.trim()) {
      error.value = '请输入邮箱验证码'
      return
    }
    if (form.password.length < 6) {
      error.value = '新密码至少 6 位'
      return
    }
    if (form.password !== form.password2) {
      error.value = '两次输入的新密码不一致'
      return
    }
  }
  loading.value = true
  try {
    if (mode.value === 'register') {
      await authStore.register({
        username: form.username,
        email: form.email.trim(),
        password: form.password,
        nickname: form.nickname || undefined,
        code: form.code.trim(),
      })
      router.push('/home')
    } else if (mode.value === 'reset') {
      const res: any = await authApi.resetPassword({
        email: form.email.trim(),
        code: form.code.trim(),
        new_password: form.password,
      })
      if (res.code !== 200) throw new Error(res.message || '重置失败')
      form.code = ''
      form.password2 = ''
      mode.value = 'login'
      notice.value = res.message || '密码已重置，请使用新密码登录'
    } else {
      await authStore.login(form.username, form.password)
      router.push('/home')
    }
  } catch (e: unknown) {
    error.value = parseApiError(e, '操作失败，请稍后重试')
  } finally {
    loading.value = false
  }
}

onBeforeUnmount(() => {
  if (timer) window.clearInterval(timer)
})
</script>

<style scoped>
.auth-wrap {
  position: relative;
  overflow: hidden;
}

.auth-bg {
  position: absolute;
  inset: 0;
  z-index: 0;
}

.auth-card {
  position: relative;
  z-index: 1;
  pointer-events: none;
}

.auth-card .card {
  pointer-events: auto;
  background: var(--bg-primary);
}

.auth-hint {
  position: absolute;
  right: 20px;
  bottom: 16px;
  z-index: 1;
  font-size: 11px;
  letter-spacing: 0.12em;
  color: var(--text-tertiary);
  pointer-events: none;
}

.reset-head { margin-bottom: 20px; }
.reset-title { margin: 0 0 6px; font-size: 18px; font-weight: 700; }
.reset-sub { margin: 0; font-size: 13px; }

.label-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 6px;
}
.label-row .form-label { margin-bottom: 0; }
.forgot-link { font-size: 12px; color: var(--accent-vermilion, #c0392b); text-decoration: none; }
.forgot-link:hover { text-decoration: underline; }

.code-row {
  display: flex;
  gap: 8px;
  align-items: stretch;
}

.code-row .form-input {
  flex: 1;
  min-width: 0;
}

.code-btn {
  flex: 0 0 auto;
  white-space: nowrap;
}

@media (max-width: 480px) {
  .auth-hint { display: none; }
}
</style>
