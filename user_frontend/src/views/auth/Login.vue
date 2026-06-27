<template>
  <div class="auth-wrap">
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
          <div class="form-group">
            <label class="form-label">密码</label>
            <input v-model="form.password" class="form-input" type="password" placeholder="请输入密码" required />
          </div>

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
  </div>
</template>

<script setup lang="ts">
import { ref, reactive } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'

const router = useRouter()
const authStore = useAuthStore()

const mode = ref<'login' | 'register'>('login')
const loading = ref(false)
const error = ref('')
const form = reactive({ username: '', email: '', password: '', nickname: '' })

async function submit() {
  error.value = ''
  loading.value = true
  try {
    if (mode.value === 'register') {
      await authStore.register({
        username: form.username,
        email: form.email,
        password: form.password,
        nickname: form.nickname || undefined,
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
</script>
