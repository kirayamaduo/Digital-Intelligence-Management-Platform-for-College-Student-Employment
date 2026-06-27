<template>
  <div class="resume-wrap">
    <!-- 左：简历列表 -->
    <aside class="resume-list">
      <div class="row" style="justify-content:space-between;align-items:center;margin-bottom:12px;">
        <h3 class="section-title" style="margin:0;">我的简历</h3>
        <button class="btn btn-sm btn-primary" @click="createResume" :disabled="creating">新建</button>
      </div>
      <div v-if="loadingList" class="empty-state">加载中…</div>
      <div v-else-if="!resumes.length" class="empty-state">还没有简历<br>点「新建」开始</div>
      <div
        v-for="r in resumes"
        :key="r.id"
        class="resume-item"
        :class="{ active: current && current.id === r.id }"
        @click="openResume(r.id)"
      >
        <div class="row" style="justify-content:space-between;align-items:flex-start;">
          <div style="font-weight:600;">{{ r.title || '未命名简历' }}</div>
          <span v-if="r.ai_score != null" class="resume-score">{{ r.ai_score }}</span>
        </div>
        <div class="muted" style="font-size:12px;">{{ r.intended_position || '未填写求职意向' }}</div>
      </div>
    </aside>

    <!-- 中：编辑器 -->
    <section v-if="current" class="resume-editor">
      <div class="row" style="justify-content:space-between;align-items:center;">
        <input v-model="current.title" class="form-input title-input" placeholder="简历标题" />
        <div class="row">
          <button class="btn btn-sm" @click="removeResume" style="color:var(--danger);">删除</button>
          <button class="btn btn-sm btn-primary" @click="saveResume" :disabled="saving">{{ saving ? '保存中…' : '保存' }}</button>
        </div>
      </div>

      <div class="grid-2">
        <div class="form-group"><label class="form-label">姓名</label><input v-model="current.real_name" class="form-input" /></div>
        <div class="form-group"><label class="form-label">电话</label><input v-model="current.phone" class="form-input" /></div>
        <div class="form-group"><label class="form-label">邮箱</label><input v-model="current.email" class="form-input" /></div>
        <div class="form-group"><label class="form-label">意向城市</label><input v-model="current.intended_city" class="form-input" /></div>
      </div>
      <div class="form-group"><label class="form-label">求职意向（目标岗位）</label><input v-model="current.intended_position" class="form-input" placeholder="如：前端开发工程师" /></div>

      <div class="form-group"><label class="form-label">教育经历</label><textarea v-model="current.education" class="form-input" rows="3" placeholder="学校 · 专业 · 时间 · GPA/排名"></textarea></div>
      <div class="form-group"><label class="form-label">实习 / 工作经历</label><textarea v-model="current.experience" class="form-input" rows="4" placeholder="公司 · 岗位 · 时间 · 职责与成果（建议量化）"></textarea></div>
      <div class="form-group"><label class="form-label">项目经历</label><textarea v-model="current.projects" class="form-input" rows="4" placeholder="项目名 · 你的角色 · 技术栈 · 成果（建议用 STAR）"></textarea></div>
      <div class="form-group"><label class="form-label">技能</label><textarea v-model="current.skill_text" class="form-input" rows="2" placeholder="如：Vue、TypeScript、Python、SQL…"></textarea></div>
      <div class="form-group"><label class="form-label">自我评价</label><textarea v-model="current.self_evaluation" class="form-input" rows="2"></textarea></div>
    </section>
    <section v-else class="resume-editor empty-state" style="align-self:center;">从左侧选择或新建一份简历</section>

    <!-- 右：简历顾问 -->
    <aside v-if="current" class="resume-advisor">
      <h3 class="section-title" style="margin-top:0;">简历顾问</h3>
      <p class="muted" style="font-size:13px;">选择一个目标岗位，AI 顾问会给出匹配评分与可执行的优化建议。</p>

      <div class="form-group">
        <label class="form-label">目标岗位（可选）</label>
        <select v-model="targetJobId" class="form-input">
          <option :value="null">— 按求职意向通用评估 —</option>
          <option v-for="j in jobs" :key="j.id" :value="j.id">{{ j.title }} · {{ j.company }}</option>
        </select>
      </div>
      <button class="btn btn-primary" style="width:100%;justify-content:center;" @click="optimize" :disabled="optimizing">
        {{ optimizing ? '顾问分析中…' : '让简历顾问优化' }}
      </button>

      <div v-if="advice" class="advice-box">
        <div v-if="advice.score != null" class="advice-score-row">
          <div class="advice-score">{{ advice.score }}</div>
          <div>
            <div class="muted" style="font-size:11px;">匹配评分</div>
            <div style="font-size:13px;">目标：{{ advice.target }}</div>
          </div>
        </div>
        <p v-if="advice.summary" style="font-weight:600;margin:8px 0;">{{ advice.summary }}</p>

        <template v-if="advice.strengths?.length">
          <div class="advice-h">亮点</div>
          <ul class="advice-ul"><li v-for="(s,i) in advice.strengths" :key="'s'+i">{{ s }}</li></ul>
        </template>
        <template v-if="advice.gaps?.length">
          <div class="advice-h">差距</div>
          <ul class="advice-ul"><li v-for="(s,i) in advice.gaps" :key="'g'+i">{{ s }}</li></ul>
        </template>
        <template v-if="advice.suggestions?.length">
          <div class="advice-h">优化建议</div>
          <ul class="advice-ul"><li v-for="(s,i) in advice.suggestions" :key="'u'+i">{{ s }}</li></ul>
        </template>
      </div>
    </aside>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import api from '../../api'

const route = useRoute()

const resumes = ref<any[]>([])
const loadingList = ref(false)
const creating = ref(false)
const saving = ref(false)
const current = ref<any>(null)

const jobs = ref<any[]>([])
const targetJobId = ref<number | null>(null)
const optimizing = ref(false)
const advice = ref<any>(null)

async function fetchList() {
  loadingList.value = true
  try { const res: any = await api.get('/api/v1/resume'); resumes.value = res.data || [] }
  catch { resumes.value = [] } finally { loadingList.value = false }
}

async function openResume(id: number) {
  advice.value = null
  try {
    const res: any = await api.get(`/api/v1/resume/${id}`)
    if (res.code === 200) {
      current.value = res.data
      if (res.data.ai_feedback) {
        try { advice.value = { target: res.data.ai_target_job, ...JSON.parse(res.data.ai_feedback) } } catch {}
      }
    }
  } catch {}
}

async function createResume() {
  creating.value = true
  try {
    const res: any = await api.post('/api/v1/resume', { title: '我的简历' })
    if (res.code === 200) { await fetchList(); await openResume(res.data.id) }
  } catch {} finally { creating.value = false }
}

async function saveResume() {
  if (!current.value) return
  saving.value = true
  try {
    const { id, ...body } = current.value
    await api.put(`/api/v1/resume/${id}`, body)
    await fetchList()
  } catch {} finally { saving.value = false }
}

async function removeResume() {
  if (!current.value) return
  if (!confirm('确定删除这份简历？')) return
  try {
    await api.delete(`/api/v1/resume/${current.value.id}`)
    current.value = null; advice.value = null
    await fetchList()
  } catch {}
}

async function fetchJobs() {
  try { const res: any = await api.get('/api/v1/portal/jobs', { params: { page: 1, page_size: 50 } }); jobs.value = res.data?.items || [] }
  catch { jobs.value = [] }
}

async function optimize() {
  if (!current.value) return
  // 先保存，确保顾问看到的是最新内容
  await saveResume()
  optimizing.value = true
  advice.value = null
  try {
    const res: any = await api.post(`/api/v1/resume/${current.value.id}/optimize`, { target_job_id: targetJobId.value })
    if (res.code === 200) { advice.value = res.data; await fetchList() }
  } catch {} finally { optimizing.value = false }
}

onMounted(async () => {
  await Promise.all([fetchList(), fetchJobs()])
  // 来自岗位详情页的「用此岗位优化简历」：预选目标岗位并打开一份简历
  const jobQ = route.query.job
  if (jobQ) {
    const jid = Number(jobQ)
    if (!Number.isNaN(jid)) targetJobId.value = jid
    if (resumes.value.length) await openResume(resumes.value[0].id)
  }
})
</script>

<style scoped>
.resume-wrap { display: grid; grid-template-columns: 240px 1fr 320px; gap: 20px; align-items: start; }
.resume-list, .resume-advisor { position: sticky; top: 0; }
.resume-item {
  border: 1px solid var(--border-light); padding: 12px; margin-bottom: 8px;
  cursor: pointer; transition: all 0.2s;
}
.resume-item:hover { border-color: var(--accent-vermilion); }
.resume-item.active { border-color: var(--accent-vermilion); background: var(--bg-secondary); }
.resume-score, .advice-score {
  color: var(--accent-vermilion); font-weight: 600;
}
.resume-score { font-size: 18px; }
.title-input { font-size: 18px; font-weight: 600; max-width: 60%; }
.grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 0 16px; }
textarea.form-input { resize: vertical; font-family: inherit; line-height: 1.6; }
.advice-box { margin-top: 16px; border-top: 1px solid var(--border-light); padding-top: 12px; }
.advice-score-row { display: flex; align-items: center; gap: 12px; }
.advice-score { font-size: 36px; line-height: 1; }
.advice-h { font-weight: 600; margin: 12px 0 4px; font-size: 13px; color: var(--text-secondary); }
.advice-ul { margin: 0; padding-left: 18px; }
.advice-ul li { font-size: 13px; line-height: 1.7; color: var(--text-secondary); }
@media (max-width: 1100px) {
  .resume-wrap { grid-template-columns: 1fr; }
  .resume-list, .resume-advisor { position: static; }
}
</style>
