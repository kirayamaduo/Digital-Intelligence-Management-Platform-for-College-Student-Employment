<template>
  <div class="onboarding-overlay" @click.self="onSkip">
    <div class="onboarding-panel">
      <div class="ob-steps">
        <span v-for="i in 4" :key="i" class="ob-dot" :class="{ active: step >= i, current: step === i }"></span>
      </div>

      <!-- Step 1: 欢迎 -->
      <div v-if="step === 1" class="ob-body">
        <h2 class="ob-title">欢迎使用智绘职路</h2>
        <p class="ob-desc">大学生求职全流程 AI 服务平台 —— 从看岗位、改简历、模拟面试到政策问答，数字员工全程陪伴。</p>
        <ul class="ob-list">
          <li>浏览真实岗位与政策资讯</li>
          <li>简历顾问 AI 评分与优化建议</li>
          <li>多面试官模拟面试 + 投递进度追踪</li>
        </ul>
      </div>

      <!-- Step 2: 画像 -->
      <div v-if="step === 2" class="ob-body">
        <h2 class="ob-title">完善你的求职画像</h2>
        <p class="ob-desc">画像用于智能推荐、问数过滤与数字员工个性化建议，约 30 秒填完。</p>
        <div class="ob-form">
          <div class="form-group">
            <label class="form-label">专业方向</label>
            <input v-model="form.major" class="form-input" placeholder="如：软件工程" />
          </div>
          <div class="form-group">
            <label class="form-label">意向城市</label>
            <input v-model="form.target_city" class="form-input" placeholder="如：成都" />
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
            <input v-model="form.target_position" class="form-input" placeholder="如：前端开发工程师" />
          </div>
        </div>
        <p v-if="saveErr" class="ob-err">{{ saveErr }}</p>
      </div>

      <!-- Step 3: 功能导览 -->
      <div v-if="step === 3" class="ob-body">
        <h2 class="ob-title">平台核心能力</h2>
        <p class="ob-desc">建议按这条路径体验完整求职闭环：</p>
        <div class="ob-features">
          <div v-for="f in features" :key="f.path" class="ob-feature" @click="goFeature(f.path)">
            <div class="ob-feature-icon" v-html="f.icon"></div>
            <div>
              <div class="ob-feature-title">{{ f.title }}</div>
              <div class="muted" style="font-size:12px;">{{ f.desc }}</div>
            </div>
          </div>
        </div>
      </div>

      <!-- Step 4: 完成 -->
      <div v-if="step === 4" class="ob-body ob-center">
        <div class="ob-check">✓</div>
        <h2 class="ob-title">准备就绪</h2>
        <p class="ob-desc">你的画像已保存。接下来可以去就业资讯挑岗位，或创建第一份简历。</p>
      </div>

      <div class="ob-footer">
        <button v-if="step > 1 && step < 4" class="btn btn-text" @click="step--">上一步</button>
        <button v-else-if="step === 1" class="btn btn-text" @click="onSkip">跳过引导</button>
        <span style="flex:1"></span>
        <button v-if="step < 4" class="btn btn-primary" @click="onNext" :disabled="saving">
          {{ saving ? '保存中…' : step === 3 ? '下一步' : '继续' }}
        </button>
        <button v-else class="btn btn-primary" @click="onDone">开始探索</button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { authApi } from '../api/auth'
import { useAuthStore } from '../stores/auth'

const emit = defineEmits<{ done: [] }>()
const router = useRouter()
const authStore = useAuthStore()

const step = ref(1)
const saving = ref(false)
const saveErr = ref('')
const form = reactive({
  major: '',
  target_city: '',
  current_stage: '',
  target_position: '',
})

const features = [
  { title: '就业资讯', desc: '浏览岗位 · 省市区筛选', path: '/home', icon: '📋' },
  { title: '简历优化', desc: 'AI 顾问评分与改写', path: '/resume', icon: '📄' },
  { title: '政策问答', desc: 'RAG 检索增强问答', path: '/policy', icon: '📚' },
  { title: '模拟面试', desc: '多面试官协作演练', path: '/interview', icon: '🎤' },
]

onMounted(() => {
  const u: any = authStore.user || {}
  form.major = u.major || ''
  form.target_city = u.target_city || ''
  form.current_stage = u.current_stage || ''
  form.target_position = u.target_position || ''
})

async function saveProfile() {
  saveErr.value = ''
  saving.value = true
  try {
    const res: any = await authApi.updateProfile({ ...form })
    if (res.code !== 200) throw new Error(res.message || '保存失败')
    await authStore.fetchProfile()
    return true
  } catch (e: any) {
    saveErr.value = e?.message || '画像保存失败，可稍后到「个人画像」补充'
    return false
  } finally {
    saving.value = false
  }
}

async function onNext() {
  if (step.value === 2) {
    const ok = await saveProfile()
    if (!ok) return
  }
  step.value++
}

function goFeature(path: string) {
  emit('done')
  router.push(path)
}

function onDone() {
  emit('done')
  router.push('/home')
}

function onSkip() {
  emit('done')
}
</script>

<style scoped>
.onboarding-overlay {
  position: fixed; inset: 0; z-index: 1000;
  background: rgba(30, 28, 26, 0.45);
  display: flex; align-items: center; justify-content: center;
  padding: 24px;
}
.onboarding-panel {
  width: 100%; max-width: 520px; max-height: 90vh; overflow-y: auto;
  background: var(--bg-card, #fff);
  border-radius: 12px;
  box-shadow: 0 20px 60px rgba(0,0,0,0.18);
  padding: 28px 32px 24px;
}
.ob-steps { display: flex; justify-content: center; gap: 8px; margin-bottom: 24px; }
.ob-dot {
  width: 8px; height: 8px; border-radius: 50%;
  background: var(--border-light, #e0dfdb);
  transition: all 0.2s;
}
.ob-dot.active { background: var(--accent-sage, #7B8D6E); }
.ob-dot.current { width: 24px; border-radius: 4px; background: var(--accent-vermilion, #C23B22); }
.ob-title {
  font-family: var(--font-serif);
  font-size: 22px; font-weight: 600; margin: 0 0 10px;
  letter-spacing: 0.06em;
}
.ob-desc { color: var(--text-secondary); font-size: 14px; line-height: 1.7; margin: 0 0 16px; }
.ob-list { margin: 0; padding-left: 20px; line-height: 2; color: var(--text-primary); font-size: 14px; }
.ob-form .form-group { margin-bottom: 12px; }
.ob-err { color: var(--danger); font-size: 13px; margin-top: 8px; }
.ob-features { display: flex; flex-direction: column; gap: 10px; }
.ob-feature {
  display: flex; gap: 14px; align-items: center;
  padding: 12px 14px; border: 1px solid var(--border-light);
  border-radius: 8px; cursor: pointer; transition: background 0.15s;
}
.ob-feature:hover { background: var(--bg-secondary, #f7f7f5); }
.ob-feature-icon { font-size: 24px; width: 36px; text-align: center; }
.ob-feature-title { font-weight: 600; font-size: 14px; }
.ob-center { text-align: center; padding: 12px 0; }
.ob-check {
  width: 56px; height: 56px; border-radius: 50%; margin: 0 auto 16px;
  background: var(--success, #6B8E5A); color: #fff;
  font-size: 28px; line-height: 56px; font-weight: 700;
}
.ob-footer { display: flex; align-items: center; margin-top: 24px; padding-top: 16px; border-top: 1px solid var(--border-light); }
</style>
