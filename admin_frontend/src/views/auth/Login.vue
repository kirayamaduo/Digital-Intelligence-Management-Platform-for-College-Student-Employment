<template>
  <div class="login-page">
    <div class="login-bg" aria-hidden="true">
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

    <div class="login-container">
      <div class="login-brand">
        <span class="brand-tag">管理后台</span>
        <h1 class="brand-title">数智职导</h1>
        <p class="brand-subtitle">数据 · AI 中台 · 运营管理</p>
      </div>
      
      <form class="login-form" @submit.prevent="handleLogin">
        <div class="form-group">
          <label class="form-label">用户名</label>
          <input 
            v-model="username" 
            class="form-input" 
            placeholder="请输入用户名"
            autocomplete="username"
          />
        </div>
        
        <div class="form-group">
          <label class="form-label">密码</label>
          <input 
            v-model="password" 
            type="password" 
            class="form-input" 
            placeholder="请输入密码"
            autocomplete="current-password"
          />
        </div>
        
        <p v-if="error" class="error-msg">{{ error }}</p>
        
        <button type="submit" class="btn btn-primary login-btn" :disabled="loading">
          {{ loading ? '登录中...' : '登 录' }}
        </button>
        
        <div class="login-footer">
          <span class="footer-text">管理员账号由超级管理员统一分配</span>
        </div>
      </form>
    </div>

    <span class="login-hint">拖拽旋转 · 滚轮缩放</span>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../../stores/auth'
import NeuralCanvas from '../../components/NeuralCanvas.vue'

const router = useRouter()
const route = useRoute()
const authStore = useAuthStore()
const username = ref('')
const password = ref('')
const error = ref(route.query.reason === 'admin-only' ? '管理端仅限管理员账号登录，普通用户请前往学生端。' : '')
const loading = ref(false)

async function handleLogin() {
  if (!username.value || !password.value) {
    error.value = '请输入用户名和密码'
    return
  }
  
  loading.value = true
  error.value = ''
  
  try {
    await authStore.login(username.value, password.value)
    router.push('/dashboard')
  } catch (e: any) {
    error.value = e?.response?.data?.detail || e?.response?.data?.message || '登录失败，请检查用户名和密码'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-page {
  position: relative;
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--bg-primary);
  padding: 24px;
  overflow: hidden;
}

.login-bg {
  position: absolute;
  inset: 0;
  z-index: 0;
}

.login-container {
  position: relative;
  z-index: 1;
  width: 400px;
  max-width: 100%;
  pointer-events: none;
}

.login-brand {
  text-align: center;
  margin-bottom: 48px;
}

.brand-tag {
  display: inline-block;
  font-size: 12px;
  letter-spacing: 0.3em;
  color: var(--accent-indigo);
  border: 1px solid var(--accent-indigo);
  border-radius: 2px;
  padding: 3px 12px;
  margin-bottom: 16px;
}

.brand-title {
  font-size: 32px;
  font-weight: 600;
  letter-spacing: 0.2em;
  margin-bottom: 8px;
  color: var(--text-primary);
}

.brand-subtitle {
  font-size: 14px;
  color: var(--text-tertiary);
  letter-spacing: 0.1em;
}

.login-form {
  pointer-events: auto;
  border: 1px solid var(--border-color);
  padding: 40px;
  background: var(--bg-primary);
}

.login-btn {
  width: 100%;
  justify-content: center;
  margin-top: 8px;
  padding: 12px;
  font-size: 16px;
  letter-spacing: 0.15em;
  background: var(--accent-indigo);
  border-color: var(--accent-indigo);
  color: #fff;
}
.login-btn:hover { opacity: 0.92; }

.error-msg {
  color: var(--danger);
  font-size: 13px;
  margin-bottom: 12px;
  text-align: center;
}

.login-footer {
  text-align: center;
  margin-top: 24px;
  font-size: 13px;
}

.footer-text {
  color: var(--text-tertiary);
}

.footer-link {
  color: var(--accent-indigo);
  margin-left: 4px;
  text-decoration: underline;
  text-underline-offset: 3px;
}

.login-hint {
  position: absolute;
  right: 20px;
  bottom: 16px;
  z-index: 1;
  font-size: 11px;
  letter-spacing: 0.12em;
  color: var(--text-tertiary);
  pointer-events: none;
}

@media (max-width: 480px) {
  .login-hint { display: none; }
}
</style>
