<template>
  <div class="grid-2">
    <!-- 画像编辑 -->
    <div class="card">
      <div class="card-header"><span class="card-title">基本画像</span></div>
      <form @submit.prevent="save">
        <div class="form-group">
          <label class="form-label">昵称</label>
          <input v-model="form.nickname" class="form-input" placeholder="请输入昵称" />
        </div>
        <div class="form-group">
          <label class="form-label">专业方向</label>
          <input v-model="form.major" class="form-input" placeholder="如：计算机科学与技术" />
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
        <div class="form-group">
          <label class="form-label">技能关键词（逗号分隔）</label>
          <input v-model="form.skillsText" class="form-input" placeholder="如：Vue, TypeScript, 数据可视化" />
        </div>
        <div class="row" style="justify-content:flex-end;">
          <span v-if="saved" style="color:var(--success);font-size:13px;margin-right:auto;">已保存</span>
          <button type="button" class="btn" @click="reset">重置</button>
          <button type="submit" class="btn btn-primary" :disabled="loading">{{ loading ? '保存中…' : '保存画像' }}</button>
        </div>
      </form>
    </div>

    <!-- 画像概况 -->
    <div>
      <div class="card">
        <div class="card-header"><span class="card-title">画像概况</span></div>
        <p style="margin-bottom:16px;">完善画像可提升智能问数过滤、数字员工上下文与交流撮合的精准度。</p>
        <div style="display:flex;flex-direction:column;gap:12px;">
          <div class="row"><span class="muted" style="width:88px;">用户名</span><span>{{ user?.username || '-' }}</span></div>
          <div class="row"><span class="muted" style="width:88px;">专业方向</span><span>{{ user?.major || '未填写' }}</span></div>
          <div class="row"><span class="muted" style="width:88px;">意向城市</span><span>{{ user?.target_city || '未填写' }}</span></div>
          <div class="row"><span class="muted" style="width:88px;">当前阶段</span><span>{{ user?.current_stage || '未填写' }}</span></div>
          <div class="row"><span class="muted" style="width:88px;">目标岗位</span><span>{{ user?.target_position || '未填写' }}</span></div>
          <div class="row" style="align-items:flex-start;"><span class="muted" style="width:88px;">技能标签</span>
            <span class="row" style="gap:6px;" v-if="user?.skills?.length">
              <span v-for="s in user.skills" :key="s" class="tag">{{ s }}</span>
            </span>
            <span v-else class="muted">未填写</span>
          </div>
        </div>
        <hr class="divider" />
        <button type="button" class="btn btn-text btn-sm" style="margin-bottom:12px;" @click="replayOnboarding">重新查看新手指引</button>
        <div class="row"><span class="muted" style="width:88px;">画像完整度</span>
          <div style="flex:1;height:6px;background:var(--bg-tertiary);">
            <div :style="{ width: completeness + '%', height: '100%', background: 'var(--accent-sage)' }"></div>
          </div>
          <span style="font-family:var(--font-serif);">{{ completeness }}%</span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { storeToRefs } from 'pinia'
import { authApi } from '../../api/auth'
import { useAuthStore } from '../../stores/auth'

const authStore = useAuthStore()
const router = useRouter()
const { user } = storeToRefs(authStore)

const loading = ref(false)
const saved = ref(false)
const form = reactive({ nickname: '', major: '', target_city: '', current_stage: '', target_position: '', skillsText: '' })

const completeness = computed(() => {
  const fields = [form.major, form.target_city, form.current_stage, form.target_position, form.nickname, form.skillsText]
  const filled = fields.filter(Boolean).length
  return Math.round((filled / fields.length) * 100)
})

function reset() {
  const u: any = user.value || {}
  form.nickname = u.nickname || ''
  form.major = u.major || ''
  form.target_city = u.target_city || ''
  form.current_stage = u.current_stage || ''
  form.target_position = u.target_position || ''
  form.skillsText = (u.skills || []).join(', ')
}

async function save() {
  loading.value = true
  saved.value = false
  try {
    const { skillsText, ...rest } = form
    const skills = skillsText ? skillsText.split(',').map(s => s.trim()).filter(Boolean) : []
    const res: any = await authApi.updateProfile({ ...rest, skills })
    if (res.code !== 200) throw new Error(res.message)
    await authStore.fetchProfile()
    saved.value = true
    setTimeout(() => (saved.value = false), 2500)
  } catch (e) {
    // 静默：错误提示交由全局拦截
  } finally {
    loading.value = false
  }
}

function replayOnboarding() {
  const id = user.value?.id
  if (id) localStorage.removeItem(`onboarding_done_${id}`)
  sessionStorage.setItem('force_onboarding', '1')
  router.push('/home')
}

onMounted(async () => {
  if (!user.value) await authStore.fetchProfile()
  reset()
})
</script>
