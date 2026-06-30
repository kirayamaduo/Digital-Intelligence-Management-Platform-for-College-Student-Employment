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
        <h1>数 智 职 导</h1>
        <p>大学生求职全流程 AI 服务 · 学生端</p>
      </div>

      <div class="card">
        <div class="feed-tabs" style="margin-bottom:24px;">
          <button class="feed-tab" :class="{ active: mode === 'login' }" @click="mode = 'login'">登录</button>
          <button class="feed-tab" :class="{ active: mode === 'register' }" @click="mode = 'register'">注册</button>
        </div>

        <form @submit.prevent="submit">
          <div v-if="mode === 'register'" class="form-group">
            <label class="form-label">昵称</label>
            <input v-model="form.nickname" class="form-input" placeholder="请输入昵称" />
          </div>
          <div class="form-group">
            <label class="form-label">用户名</label>
            <input v-model="form.username" class="form-input" placeholder="请输入用户名" required />
          </div>
          <div v-if="mode === 'register'" class="form-group">
            <label class="form-label">邮箱</label>
            <input v-model="form.email" class="form-input" type="email" placeholder="name@example.com" required />
          </div>
          <div v-if="mode === 'register'" class="form-group">
            <label class="form-label">邮箱验证码</label>
            <div class="code-row">
              <input v-model="form.code" class="form-input" inputmode="numeric" maxlength="6" placeholder="请输入6位验证码" required />
              <button
                type="button"
                class="btn btn-secondary code-btn"
                :disabled="countdown > 0 || sending"
                @click="sendCode"
              >
                {{ countdown > 0 ? `${countdown}s 后重发` : (sending ? '发送中…' : '获取验证码') }}
              </button>
            </div>
          </div>
          <div class="form-group">
            <label class="form-label">密码</label>
            <input v-model="form.password" class="form-input" type="password" placeholder="请输入密码" required />
          </div>

          <p v-if="notice" style="color:var(--success, #16a34a);font-size:13px;margin-bottom:12px;">{{ notice }}</p>
          <p v-if="error" style="color:var(--danger);font-size:13px;margin-bottom:12px;">{{ error }}</p>

          <button class="btn btn-primary" style="width:100%;justify-content:center;" type="submit" :disabled="loading">
            {{ loading ? '处理中…' : (mode === 'register' ? '注 册' : '登 录') }}
          </button>
        </form>

        <p style="text-align:center;margin-top:16px;font-size:13px;" class="muted">
          <template v-if="mode === 'login'">初次使用？ <a href="javascript:void(0)" @click="mode = 'register'">注册账号</a></template>
          <template v-else>已有账号？ <a href="javascript:void(0)" @click="mode = 'login'">去登录</a></template>
        </p>
      </div>
    </div>

    <span class="auth-hint">拖拽旋转 · 滚轮缩放</span>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import { authApi } from '../../api/auth'
import NeuralCanvas from '../../components/NeuralCanvas.vue'

const router = useRouter()
const authStore = useAuthStore()

const mode = ref<'login' | 'register'>('login')
const loading = ref(false)
const sending = ref(false)
const error = ref('')
const notice = ref('')
const countdown = ref(0)
let timer: number | undefined
const form = reactive({ username: '', email: '', password: '', nickname: '', code: '' })

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

function startCountdown(seconds = 60) {
  countdown.value = seconds
  timer = window.setInterval(() => {
    countdown.value -= 1
    if (countdown.value <= 0) {
      window.clearInterval(timer)
      timer = undefined
    }
  }, 1000)
}

async function sendCode() {
  error.value = ''
  notice.value = ''
  if (!EMAIL_RE.test(form.email.trim())) {
    error.value = '请输入有效的邮箱地址'
    return
  }
  sending.value = true
  try {
    const res: any = await authApi.sendEmailCode(form.email.trim())
    if (res.code !== 200) throw new Error(res.message || '验证码发送失败')
    notice.value = res.message || '验证码已发送，请查收邮箱'
    startCountdown(60)
  } catch (e: any) {
    error.value = e?.message || e?.response?.data?.message || '验证码发送失败，请稍后重试'
  } finally {
    sending.value = false
  }
}

async function submit() {
  error.value = ''
  notice.value = ''
  if (mode.value === 'register') {
    if (!EMAIL_RE.test(form.email.trim())) {
      error.value = '请输入有效的邮箱地址'
      return
    }
    if (!form.code.trim()) {
      error.value = '请输入邮箱验证码'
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
    } else {
      await authStore.login(form.username, form.password)
    }
    router.push('/home')
  } catch (e: any) {
    error.value = e?.message || e?.response?.data?.message || '操作失败，请稍后重试'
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
