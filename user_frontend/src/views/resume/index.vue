<template>
  <div class="resume-wrap" :class="{ 'single-col': !current }">
    <!-- 左：简历列表 -->
    <aside class="resume-list">
      <div class="row" style="justify-content:space-between;align-items:center;margin-bottom:12px;">
        <h3 class="section-title" style="margin:0;">我的简历</h3>
        <div class="row" style="gap:6px;">
          <button class="btn btn-sm" @click="triggerUpload" :disabled="importing">上传</button>
          <button class="btn btn-sm btn-primary" @click="createResume" :disabled="creating">新建</button>
        </div>
      </div>
      <input ref="fileInput" type="file" accept=".pdf,.doc,.docx,.txt,.md" style="display:none" @change="onFilePicked" />
      <div v-if="loadingList" class="loading-stack"><div class="skeleton-card"></div><div class="skeleton-card"></div></div>
      <p v-else-if="!resumes.length" class="muted" style="font-size:12px;line-height:1.8;">
        还没有简历。右上角「新建」空白简历，或「上传」已有 PDF/Word 自动解析。
      </p>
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

    <!-- 中：编辑区 + 底部顾问 -->
    <div v-if="current" class="resume-main">
      <div class="editor-toolbar no-print">
        <input v-model="current.title" class="form-input title-input" placeholder="简历标题（可自定义，如 张三-前端工程师）" />
        <div class="row" style="gap:8px;">
          <button class="btn btn-sm" @click="openPreview">预览 / 导出 PDF</button>
          <button class="btn btn-sm" style="color:var(--danger);" @click="removeResume">删除</button>
          <button class="btn btn-sm btn-primary" @click="saveResume" :disabled="saving">{{ saving ? '保存中…' : '保存' }}</button>
        </div>
      </div>

      <div class="resume-readiness">
        <div class="row" style="justify-content:space-between;margin-bottom:10px;">
          <span class="card-title">简历完成度</span>
          <span class="tag" :class="completion >= 70 ? 'tag-success' : 'tag-warning'">{{ completion }}%</span>
        </div>
        <div class="progress-track"><div class="progress-fill" :style="{ width: completion + '%' }"></div></div>
        <p class="muted" style="font-size:12px;margin:10px 0 0;">提示：板块名、字段名、数量都可自定义，按你自己的简历结构来。鼠标悬停板块右上角可调整顺序或删除。</p>
      </div>

      <!-- 基本信息 -->
      <section class="edit-card">
        <div class="edit-card-head"><h3 class="ec-title">基本信息</h3></div>
        <div class="grid-2">
          <div class="form-group"><label class="form-label">姓名</label><input v-model="current.content.basics.name" class="form-input" placeholder="如：张三" /></div>
          <div class="form-group"><label class="form-label">头衔 / 求职意向</label><input v-model="current.content.basics.headline" class="form-input" placeholder="如：前端开发工程师 / 应届生求职" /></div>
        </div>
        <label class="form-label">联系方式 / 基本信息（字段可自定义）</label>
        <div v-for="(c, ci) in current.content.basics.contacts" :key="c._k" class="kv-row">
          <input v-model="c.label" class="form-input kv-label" placeholder="字段名，如 电话" />
          <input v-model="c.value" class="form-input kv-value" :placeholder="c.label || '内容'" />
          <button class="icon-btn" title="删除" @click="current.content.basics.contacts.splice(ci,1)">✕</button>
        </div>
        <button class="btn btn-sm add-line" @click="addContact">＋ 添加信息项</button>
      </section>

      <!-- 自定义板块 -->
      <section v-for="(sec, si) in current.content.sections" :key="sec._k" class="edit-card">
        <div class="edit-card-head">
          <input v-model="sec.title" class="form-input sec-title-input" placeholder="板块标题，如 教育经历" />
          <div class="sec-tools">
            <select v-model="sec.layout" class="form-input layout-select" title="板块样式">
              <option value="timeline">条目式</option>
              <option value="text">纯文本</option>
              <option value="tags">标签</option>
            </select>
            <button class="icon-btn" title="上移" :disabled="si===0" @click="moveSection(si,-1)">↑</button>
            <button class="icon-btn" title="下移" :disabled="si===current.content.sections.length-1" @click="moveSection(si,1)">↓</button>
            <button class="icon-btn" title="删除板块" @click="current.content.sections.splice(si,1)">✕</button>
          </div>
        </div>
        <p v-if="sectionHint(sec.title)" class="sec-hint">{{ sectionHint(sec.title) }}</p>

        <!-- 条目式 -->
        <template v-if="sec.layout === 'timeline'">
          <div v-for="(it, ii) in sec.items" :key="it._k" class="entry">
            <div class="entry-head">
              <span class="entry-tag">条目 {{ ii + 1 }}</span>
              <button class="icon-btn" title="删除条目" @click="sec.items.splice(ii,1)">✕</button>
            </div>
            <div class="fields-grid">
              <div v-for="(f, fi) in it.fields" :key="f._k" class="field-cell">
                <input v-model="f.label" class="form-input field-label" placeholder="字段名" />
                <div class="field-value-row">
                  <input v-model="f.value" class="form-input" :placeholder="f.label || '内容'" />
                  <button class="icon-btn" title="删除字段" @click="it.fields.splice(fi,1)">✕</button>
                </div>
              </div>
            </div>
            <button class="btn btn-sm add-line" @click="addField(it)">＋ 添加字段</button>
            <textarea v-model="it.detail" class="form-input entry-detail" rows="3" :placeholder="detailHint(sec.title)"></textarea>
          </div>
          <button class="btn btn-sm add-line" @click="addItem(sec)">＋ 添加条目</button>
        </template>

        <!-- 纯文本 -->
        <template v-else-if="sec.layout === 'text'">
          <textarea v-model="firstItem(sec).detail" class="form-input" rows="4" :placeholder="detailHint(sec.title)"></textarea>
        </template>

        <!-- 标签 -->
        <template v-else>
          <textarea v-model="firstItem(sec).detail" class="form-input" rows="2" :placeholder="detailHint(sec.title) || '用顿号、逗号或换行分隔，如：Vue、TypeScript、Python'"></textarea>
          <div v-if="tagPreview(firstItem(sec).detail).length" class="tag-preview">
            <span v-for="(t,ti) in tagPreview(firstItem(sec).detail)" :key="ti" class="tag">{{ t }}</span>
          </div>
        </template>
      </section>

      <!-- 添加板块 -->
      <section class="add-section no-print">
        <div class="add-section-title">添加板块</div>
        <div class="preset-chips">
          <button v-for="p in presets" :key="p.title" class="preset-chip" @click="addPreset(p)">＋ {{ p.title }}</button>
          <button class="preset-chip custom" @click="addCustomSection">＋ 自定义板块</button>
        </div>
      </section>

      <!-- 底部：简历顾问 -->
      <section class="advisor-bottom">
        <div class="advisor-head">
          <h3 class="section-title" style="margin:0;">简历顾问</h3>
          <div class="row" style="gap:8px;">
            <select v-model="targetJobId" class="form-input" style="min-width:240px;">
              <option :value="null">— 按求职意向通用评估 —</option>
              <option v-for="j in jobs" :key="j.id" :value="j.id">{{ j.title }} · {{ j.company }}</option>
            </select>
            <button class="btn btn-primary btn-sm" @click="optimize" :disabled="optimizing">
              {{ optimizing ? '顾问分析中…' : '让简历顾问优化' }}
            </button>
          </div>
        </div>

        <div v-if="!advice" class="advisor-empty muted">
          选择目标岗位后点击「让简历顾问优化」，AI 会给出匹配评分、亮点、差距与可执行的改写建议。
        </div>

        <div v-else class="advice-grid">
          <div class="advice-score-card" v-if="advice.score != null">
            <div class="advice-score">{{ advice.score }}</div>
            <div class="muted" style="font-size:11px;">匹配评分</div>
            <div style="font-size:12px;margin-top:4px;">目标：{{ advice.target }}</div>
          </div>
          <div class="advice-body">
            <p v-if="advice.summary" style="font-weight:600;margin:0 0 10px;">{{ advice.summary }}</p>
            <div class="advice-cols">
              <div v-if="advice.strengths?.length">
                <div class="advice-h">亮点</div>
                <ul class="advice-ul"><li v-for="(s,i) in advice.strengths" :key="'s'+i">{{ s }}</li></ul>
              </div>
              <div v-if="advice.gaps?.length">
                <div class="advice-h">差距</div>
                <ul class="advice-ul"><li v-for="(s,i) in advice.gaps" :key="'g'+i">{{ s }}</li></ul>
              </div>
              <div v-if="advice.suggestions?.length">
                <div class="advice-h">优化建议</div>
                <ul class="advice-ul"><li v-for="(s,i) in advice.suggestions" :key="'u'+i">{{ s }}</li></ul>
              </div>
            </div>
          </div>
        </div>
      </section>
    </div>

    <!-- 无简历 / 未选择 -->
    <section v-else class="resume-onboard">
      <div v-if="resumes.length" class="onboard-hint muted">从左侧选择一份简历开始编辑，或新建 / 上传一份。</div>
      <div class="onboard-grid">
        <button class="onboard-card" :disabled="creating" @click="createResume">
          <span class="onboard-ic">＋</span>
          <span class="onboard-title">新建空白简历</span>
          <span class="onboard-desc">带常见板块的起始结构，板块与字段都可自定义，再让 AI 顾问按目标岗位优化。</span>
        </button>
        <button class="onboard-card" :disabled="importing" @click="triggerUpload">
          <span class="onboard-ic">↑</span>
          <span class="onboard-title">上传已有简历</span>
          <span class="onboard-desc">支持 PDF / Word / txt / md，AI 按你简历的真实结构解析，可继续编辑并导出 PDF。</span>
        </button>
      </div>
      <div class="onboard-tips">
        <div class="onboard-tips-title">一份好简历的检查清单</div>
        <ul>
          <li>工作经历与项目经验按时间倒序，用 STAR + 数字量化成果。</li>
          <li>核对电话、邮箱是否正确，技能关键词对齐目标岗位 JD。</li>
          <li>字体、行距统一，建议控制在一页，导出命名「姓名_岗位.pdf」。</li>
        </ul>
      </div>
    </section>

    <!-- 预览 / 导出 PDF -->
    <div v-if="previewing && current" class="preview-overlay" @click.self="previewing = false">
      <div class="preview-dialog">
        <div class="preview-toolbar no-print">
          <div class="row" style="gap:8px;">
            <span class="form-label" style="margin:0;">模板</span>
            <button class="tpl-chip" :class="{ on: template === 'classic' }" @click="template = 'classic'">经典</button>
            <button class="tpl-chip" :class="{ on: template === 'minimal' }" @click="template = 'minimal'">简约</button>
          </div>
          <div class="row" style="gap:8px;">
            <button class="btn btn-sm btn-primary" @click="downloadPdf" :disabled="downloading">{{ downloading ? '生成中…' : '导出 PDF' }}</button>
            <button class="btn btn-sm" @click="printPreview">浏览器打印</button>
            <button class="btn btn-sm" @click="previewing = false">关闭</button>
          </div>
        </div>

        <div class="preview-scroll">
          <div class="resume-print-area">
            <div class="resume-sheet" :class="'tpl-' + template">
              <header class="rs-head">
                <h1 class="rs-name">{{ current.content.basics.name || current.title || '姓名' }}</h1>
                <div v-if="current.content.basics.headline" class="rs-role">{{ current.content.basics.headline }}</div>
                <div class="rs-contact">
                  <span v-for="(c,ci) in filledContacts" :key="ci">{{ c.label ? c.label + '：' : '' }}{{ c.value }}</span>
                </div>
              </header>

              <section v-for="(sec,si) in previewSections" :key="si" class="rs-sec">
                <h2 class="rs-h2">{{ sec.title }}</h2>
                <div class="rs-body">
                  <template v-if="sec.layout === 'tags'">
                    <span v-for="(t,ti) in tagPreview(firstItem(sec).detail)" :key="ti" class="rs-tag">{{ t }}</span>
                  </template>
                  <template v-else-if="sec.layout === 'text'">
                    <div class="rs-detail">{{ firstItem(sec).detail }}</div>
                  </template>
                  <template v-else>
                    <div v-for="(it,ii) in sec.items" :key="ii" class="rs-entry">
                      <div v-if="entryHead(it)" class="rs-entry-head">
                        <span class="rs-entry-primary">{{ entryPrimary(it) }}</span>
                        <span class="rs-entry-rest">{{ entryRest(it) }}</span>
                      </div>
                      <div v-if="it.detail" class="rs-detail">{{ it.detail }}</div>
                    </div>
                  </template>
                </div>
              </section>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 上传进度 / 状态 -->
    <div v-if="uploadModal.show" class="preview-overlay" @click.self="closeUploadIfDone">
      <div class="upload-dialog">
        <div class="upload-title">{{ uploadModal.title }}</div>
        <div v-if="uploadModal.phase !== 'error' && uploadModal.phase !== 'done'" class="upload-progress">
          <div class="progress-track"><div class="progress-fill" :style="{ width: uploadModal.percent + '%' }"></div></div>
          <div class="upload-percent">{{ uploadModal.percent }}%</div>
        </div>
        <div class="upload-msg" :class="{ err: uploadModal.phase === 'error', ok: uploadModal.phase === 'done' }">{{ uploadModal.message }}</div>
        <div v-if="uploadModal.phase === 'error' || uploadModal.phase === 'done'" class="row" style="justify-content:flex-end;margin-top:12px;">
          <button class="btn btn-sm btn-primary" @click="uploadModal.show = false">知道了</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, reactive, watch } from 'vue'
import { useRoute } from 'vue-router'
import api from '../../api'

const route = useRoute()

const resumes = ref<any[]>([])
const loadingList = ref(false)
const creating = ref(false)
const saving = ref(false)
const importing = ref(false)
const current = ref<any>(null)
const fileInput = ref<HTMLInputElement | null>(null)

const previewing = ref(false)
const downloading = ref(false)
const template = ref<'classic' | 'minimal'>('classic')

const jobs = ref<any[]>([])
const targetJobId = ref<number | null>(null)
const optimizing = ref(false)
const advice = ref<any>(null)

const uploadModal = reactive({ show: false, phase: 'upload', percent: 0, title: '上传简历', message: '' })

/* ---------- 板块预设（参考全民简历的模块化做法，含字段与填写引导） ---------- */
const presets = [
  { title: '教育经历', layout: 'timeline', fields: ['学校', '专业', '学历', '时间'] },
  { title: '实习 / 工作经历', layout: 'timeline', fields: ['公司', '职位', '时间'] },
  { title: '项目经历', layout: 'timeline', fields: ['项目名称', '担任角色', '时间'] },
  { title: '校园经历', layout: 'timeline', fields: ['组织', '角色', '时间'] },
  { title: '荣誉奖项', layout: 'text', fields: [] },
  { title: '专业技能', layout: 'tags', fields: [] },
  { title: '证书 / 语言', layout: 'tags', fields: [] },
  { title: '自我评价', layout: 'text', fields: [] },
  { title: '兴趣爱好', layout: 'tags', fields: [] },
]

const HINTS: Record<string, string> = {
  教育: '填学校、专业、学历、起止时间；可在描述里补主修课程、GPA/排名、奖学金。',
  工作: '按时间倒序。描述用 STAR：做了什么、怎么做、量化成果（如效率提升 40%）。',
  实习: '按时间倒序。描述用 STAR：做了什么、怎么做、量化成果（如效率提升 40%）。',
  项目: '写项目背景、你的角色、技术栈与可量化成果（用户量、性能、收益等）。',
  校园: '学生组织/社团职务、组织的活动与成果。',
  技能: '与目标岗位 JD 对齐，按熟练度分组，如：Vue、TypeScript、Python、SQL。',
  证书: '英语等级、职业证书、掌握语言等，用顿号或换行分隔。',
  荣誉: '奖学金、竞赛获奖、荣誉称号，每行一项。',
  自我评价: '3-4 句，突出与目标岗位匹配的特质与优势，避免空话。',
  兴趣: '与岗位/团队相关的爱好更佳。',
}
function sectionHint(title: string): string {
  for (const k in HINTS) if (title && title.includes(k)) return HINTS[k]
  return ''
}
function detailHint(title: string): string {
  return sectionHint(title) || '补充描述（可留空）'
}

/* ---------- key 管理（保证增删/排序稳定） ---------- */
let _kc = 0
const k = () => `k${Date.now()}_${_kc++}`
function withKeys(content: any) {
  const c = content && typeof content === 'object' ? content : {}
  c.basics = c.basics || { name: '', headline: '', contacts: [] }
  c.basics.contacts = (c.basics.contacts || []).map((x: any) => ({ _k: k(), label: x.label || '', value: x.value || '' }))
  c.sections = (c.sections || []).map((s: any) => ({
    _k: k(),
    title: s.title || '',
    layout: ['timeline', 'text', 'tags'].includes(s.layout) ? s.layout : 'timeline',
    items: (s.items && s.items.length ? s.items : [{ fields: [], detail: '' }]).map((it: any) => ({
      _k: k(),
      fields: (it.fields || []).map((f: any) => ({ _k: k(), label: f.label || '', value: f.value || '' })),
      detail: it.detail || '',
    })),
  }))
  return c
}
function cleanContent(content: any) {
  return {
    basics: {
      name: content.basics.name || '',
      headline: content.basics.headline || '',
      contacts: content.basics.contacts.map((c: any) => ({ label: c.label, value: c.value })),
    },
    sections: content.sections.map((s: any) => ({
      title: s.title,
      layout: s.layout,
      items: s.items.map((it: any) => ({
        fields: it.fields.map((f: any) => ({ label: f.label, value: f.value })),
        detail: it.detail,
      })),
    })),
  }
}

/* ---------- 编辑辅助 ---------- */
function firstItem(sec: any) {
  if (!sec.items || !sec.items.length) sec.items = [{ _k: k(), fields: [], detail: '' }]
  return sec.items[0]
}
function addContact() { current.value.content.basics.contacts.push({ _k: k(), label: '', value: '' }) }
function addField(it: any) { it.fields.push({ _k: k(), label: '', value: '' }) }
function addItem(sec: any) { sec.items.push({ _k: k(), fields: [], detail: '' }) }
function moveSection(i: number, dir: number) {
  const arr = current.value.content.sections
  const j = i + dir
  if (j < 0 || j >= arr.length) return
  ;[arr[i], arr[j]] = [arr[j], arr[i]]
}
function addPreset(p: any) {
  current.value.content.sections.push({
    _k: k(), title: p.title, layout: p.layout,
    items: [{ _k: k(), fields: p.fields.map((l: string) => ({ _k: k(), label: l, value: '' })), detail: '' }],
  })
}
function addCustomSection() {
  current.value.content.sections.push({
    _k: k(), title: '', layout: 'timeline',
    items: [{ _k: k(), fields: [{ _k: k(), label: '', value: '' }], detail: '' }],
  })
}

function tagPreview(detail: string): string[] {
  return (detail || '').split(/[,，、\n;；]+/).map(s => s.trim()).filter(Boolean)
}

/* ---------- 预览渲染辅助 ---------- */
const filledContacts = computed(() => current.value ? current.value.content.basics.contacts.filter((c: any) => c.value) : [])
const previewSections = computed(() => {
  if (!current.value) return []
  return current.value.content.sections.filter((s: any) => {
    if (!s.title) return false
    if (s.layout === 'timeline') return s.items.some((it: any) => it.fields.some((f: any) => f.value) || it.detail)
    return firstItem(s).detail
  })
})
function entryFields(it: any) { return it.fields.filter((f: any) => f.value) }
function entryHead(it: any) { return entryFields(it).length > 0 }
function entryPrimary(it: any) { const f = entryFields(it); return f.length ? f[0].value : '' }
function entryRest(it: any) { return entryFields(it).slice(1).map((f: any) => f.value).join('  ·  ') }

/* ---------- 完成度 ---------- */
const completion = computed(() => {
  if (!current.value) return 0
  const c = current.value.content
  const checks = [
    !!c.basics.name,
    !!c.basics.headline,
    c.basics.contacts.some((x: any) => x.value),
    c.sections.length > 0,
    c.sections.some((s: any) => s.layout === 'timeline'
      ? s.items.some((it: any) => it.fields.some((f: any) => f.value) || it.detail)
      : firstItem(s).detail),
  ]
  return Math.round((checks.filter(Boolean).length / checks.length) * 100)
})

/* ---------- API ---------- */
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
      res.data.content = withKeys(res.data.content)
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
    await api.put(`/api/v1/resume/${current.value.id}`, {
      title: current.value.title,
      content: cleanContent(current.value.content),
    })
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

/* ---------- 上传（带进度与状态弹窗） ---------- */
function triggerUpload() { fileInput.value?.click() }

async function onFilePicked(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  importing.value = true
  uploadModal.show = true
  uploadModal.phase = 'upload'
  uploadModal.percent = 0
  uploadModal.title = '上传简历'
  uploadModal.message = `正在上传「${file.name}」…`
  try {
    const fd = new FormData()
    fd.append('file', file)
    const res: any = await api.post('/api/v1/resume/import', fd, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 120000,
      onUploadProgress: (evt: any) => {
        if (evt.total) {
          uploadModal.percent = Math.round((evt.loaded / evt.total) * 100)
          if (uploadModal.percent >= 100) {
            uploadModal.phase = 'parsing'
            uploadModal.message = 'AI 正在按你简历的结构解析内容，请稍候…'
          }
        }
      },
    })
    if (res.code === 200) {
      uploadModal.phase = 'done'
      uploadModal.message = res.message || '解析成功，已生成可编辑简历'
      await fetchList()
      await openResume(res.data.id)
    } else {
      uploadModal.phase = 'error'
      uploadModal.message = res.message || '解析失败'
    }
  } catch (err: any) {
    uploadModal.phase = 'error'
    uploadModal.message = err?.response?.data?.message || '上传失败，请稍后重试'
  } finally {
    importing.value = false
    input.value = ''
  }
}
function closeUploadIfDone() {
  if (uploadModal.phase === 'done' || uploadModal.phase === 'error') uploadModal.show = false
}

/* ---------- 预览 / 导出 ---------- */
function openPreview() { previewing.value = true }
function printPreview() { window.print() }

async function downloadPdf() {
  if (!current.value) return
  downloading.value = true
  try {
    await saveResume()
    const resp: any = await api.get(`/api/v1/resume/${current.value.id}/pdf`, {
      params: { template: template.value },
      responseType: 'blob',
    })
    const blob: Blob = resp
    if (blob.type && blob.type.includes('application/json')) {
      const txt = await blob.text()
      try { alert(JSON.parse(txt).message || '导出失败') } catch { alert('导出失败') }
      return
    }
    const name = current.value.content.basics.name || current.value.title || 'resume'
    const headline = current.value.content.basics.headline || ''
    const fname = (headline ? `${name}_${headline}` : name).replace(/[\\/:*?"<>|]/g, '_')
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = `${fname}.pdf`
    document.body.appendChild(a); a.click(); a.remove()
    URL.revokeObjectURL(url)
  } catch (e: any) {
    alert(e?.response?.data?.message || '导出失败，请稍后重试')
  } finally {
    downloading.value = false
  }
}

/* ---------- 顾问 ---------- */
async function fetchJobs() {
  try { const res: any = await api.get('/api/v1/portal/jobs', { params: { page: 1, page_size: 50 } }); jobs.value = res.data?.items || [] }
  catch { jobs.value = [] }
}

/** 从路由 ?job= 预选目标岗位，并保证下拉框里有对应 option */
async function applyJobFromQuery() {
  const jobQ = route.query.job
  if (!jobQ) return
  const jid = Number(Array.isArray(jobQ) ? jobQ[0] : jobQ)
  if (Number.isNaN(jid)) return

  targetJobId.value = jid
  if (jobs.value.some(j => j.id === jid)) return

  try {
    const res: any = await api.get(`/api/v1/portal/jobs/${jid}`)
    if (res.code === 200 && res.data) {
      jobs.value = [res.data, ...jobs.value.filter(j => j.id !== jid)]
    }
  } catch { /* 岗位不存在时保留 id，便于后续列表刷新后匹配 */ }
}

async function optimize() {
  if (!current.value) return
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
  await applyJobFromQuery()
  if (route.query.job && resumes.value.length) {
    await openResume(resumes.value[0].id)
  }
})

watch(() => route.query.job, () => { applyJobFromQuery() })
</script>

<style scoped>
.resume-wrap { display: grid; grid-template-columns: 240px 1fr; gap: 20px; align-items: start; }
.resume-list { position: sticky; top: 0; }
.resume-item { border: 1px solid var(--border-light); padding: 12px; margin-bottom: 8px; cursor: pointer; transition: all 0.2s; }
.resume-item:hover { border-color: var(--accent-vermilion); }
.resume-item.active { border-color: var(--accent-vermilion); background: var(--bg-secondary); }
.resume-score { color: var(--accent-vermilion); font-weight: 600; font-size: 18px; }

.resume-main { min-width: 0; }
.editor-toolbar { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 16px; }
.title-input { font-size: 18px; font-weight: 600; max-width: 55%; }

.resume-readiness { border: 1px solid var(--border-light); background: var(--bg-secondary); padding: 14px; margin-bottom: 18px; }

/* 编辑卡片 */
.edit-card { border: 1px solid var(--border-color); padding: 18px; margin-bottom: 16px; background: var(--bg-primary); }
.edit-card-head { display: flex; align-items: center; gap: 12px; margin-bottom: 12px; }
.ec-title { font-family: var(--font-serif); font-size: 16px; margin: 0; }
.sec-title-input { font-family: var(--font-serif); font-size: 16px; font-weight: 600; flex: 1; }
.sec-tools { display: flex; align-items: center; gap: 4px; }
.layout-select { width: auto; padding: 6px 8px; font-size: 12px; }
.sec-hint { font-size: 12px; color: var(--text-tertiary); margin: -4px 0 12px; line-height: 1.7; }

.grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 0 16px; }
textarea.form-input { resize: vertical; font-family: inherit; line-height: 1.6; }

/* 联系方式 / 字段行 */
.kv-row { display: flex; gap: 8px; align-items: center; margin-bottom: 8px; }
.kv-label { flex: 0 0 130px; }
.kv-value { flex: 1; }
.icon-btn { flex: 0 0 auto; width: 28px; height: 28px; border: 1px solid var(--border-color); background: var(--bg-primary); color: var(--text-tertiary); cursor: pointer; line-height: 1; }
.icon-btn:hover:not(:disabled) { color: var(--accent-vermilion); border-color: var(--accent-vermilion); }
.icon-btn:disabled { opacity: .4; cursor: not-allowed; }
.add-line { margin-top: 4px; }

/* 条目 */
.entry { border: 1px dashed var(--border-color); padding: 12px; margin-bottom: 10px; background: var(--bg-secondary); }
.entry-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.entry-tag { font-size: 12px; color: var(--text-tertiary); font-family: var(--font-serif); letter-spacing: .05em; }
.fields-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 12px; }
.field-cell { display: flex; flex-direction: column; gap: 4px; }
.field-label { font-size: 12px; padding: 6px 10px; background: var(--bg-tertiary); }
.field-value-row { display: flex; gap: 6px; }
.entry-detail { margin-top: 8px; }

.tag-preview { margin-top: 8px; display: flex; flex-wrap: wrap; gap: 6px; }
.tag-preview .tag, .rs-tag { display: inline-block; border: 1px solid var(--border-color); padding: 2px 10px; font-size: 12px; color: var(--text-secondary); }

/* 添加板块 */
.add-section { border: 1px dashed var(--border-color); padding: 14px 16px; margin-bottom: 18px; background: var(--bg-secondary); }
.add-section-title { font-size: 13px; color: var(--text-secondary); margin-bottom: 10px; font-family: var(--font-serif); }
.preset-chips { display: flex; flex-wrap: wrap; gap: 8px; }
.preset-chip { padding: 6px 14px; font-size: 13px; border: 1px solid var(--border-color); background: var(--bg-primary); color: var(--text-secondary); cursor: pointer; transition: all .18s; }
.preset-chip:hover { border-color: var(--accent-vermilion); color: var(--accent-vermilion); }
.preset-chip.custom { border-style: dashed; }

/* 底部顾问 */
.advisor-bottom { border: 1px solid var(--border-color); border-top: 3px solid var(--accent-sage); padding: 18px; margin-top: 4px; background: var(--bg-primary); }
.advisor-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 14px; }
.advisor-empty { font-size: 13px; line-height: 1.9; border: 1px dashed var(--border-color); padding: 18px; text-align: center; }
.advice-grid { display: grid; grid-template-columns: 160px 1fr; gap: 18px; align-items: start; }
.advice-score-card { border: 1px solid var(--border-light); background: var(--bg-secondary); padding: 16px; text-align: center; }
.advice-score { font-size: 40px; line-height: 1; color: var(--accent-vermilion); font-family: var(--font-serif); }
.advice-cols { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; }
.advice-h { font-weight: 600; margin: 0 0 6px; font-size: 13px; color: var(--text-secondary); }
.advice-ul { margin: 0; padding-left: 18px; }
.advice-ul li { font-size: 13px; line-height: 1.7; color: var(--text-secondary); }

/* 引导区 */
.resume-onboard { align-self: start; }
.onboard-hint { font-size: 13px; margin-bottom: 14px; }
.onboard-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
.onboard-card { display: flex; flex-direction: column; align-items: flex-start; gap: 8px; text-align: left; padding: 22px; cursor: pointer; border: 1px solid var(--border-color); background: var(--bg-primary); transition: all .18s ease; font-family: inherit; }
.onboard-card:hover { border-color: var(--accent-vermilion); background: var(--bg-secondary); transform: translateY(-2px); }
.onboard-card:disabled { opacity: .55; cursor: not-allowed; transform: none; }
.onboard-ic { width: 40px; height: 40px; display: grid; place-items: center; border: 1px solid var(--border-color); color: var(--accent-vermilion); font-size: 22px; font-family: var(--font-serif); }
.onboard-title { font-family: var(--font-serif); font-size: 16px; letter-spacing: .04em; color: var(--text-primary); }
.onboard-desc { font-size: 13px; line-height: 1.8; color: var(--text-secondary); }
.onboard-tips { margin-top: 18px; border: 1px solid var(--border-light); border-left: 3px solid var(--accent-gold); background: rgba(184, 151, 90, 0.07); padding: 14px 18px; }
.onboard-tips-title { font-family: var(--font-serif); font-size: 14px; margin-bottom: 8px; color: var(--text-primary); }
.onboard-tips ul { margin: 0; padding-left: 18px; }
.onboard-tips li { font-size: 13px; line-height: 1.9; color: var(--text-secondary); }

/* 预览 / 弹窗 */
.preview-overlay { position: fixed; inset: 0; z-index: 1000; background: rgba(20, 20, 20, 0.5); display: flex; align-items: flex-start; justify-content: center; padding: 32px 16px; overflow: auto; }
.preview-dialog { background: var(--bg-secondary); width: min(900px, 100%); display: flex; flex-direction: column; max-height: calc(100vh - 64px); border: 1px solid var(--border-color); }
.preview-toolbar { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 12px 16px; border-bottom: 1px solid var(--border-color); background: var(--bg-primary); }
.tpl-chip { padding: 4px 12px; font-size: 12px; cursor: pointer; border: 1px solid var(--border-color); background: var(--bg-primary); color: var(--text-secondary); }
.tpl-chip.on { border-color: var(--accent-vermilion); color: var(--accent-vermilion); background: var(--bg-secondary); }
.preview-scroll { overflow: auto; padding: 24px; display: flex; justify-content: center; }

.upload-dialog { background: var(--bg-primary); width: min(420px, 100%); border: 1px solid var(--border-color); padding: 22px; margin-top: 12vh; align-self: center; }
.upload-title { font-family: var(--font-serif); font-size: 16px; margin-bottom: 14px; }
.upload-progress { display: flex; align-items: center; gap: 12px; margin-bottom: 12px; }
.upload-progress .progress-track { flex: 1; }
.upload-percent { font-size: 13px; color: var(--text-secondary); min-width: 36px; text-align: right; }
.upload-msg { font-size: 13px; line-height: 1.8; color: var(--text-secondary); }
.upload-msg.err { color: var(--danger); }
.upload-msg.ok { color: var(--success); }

/* 简历纸张（预览） */
.resume-sheet { width: 760px; min-height: 1000px; background: #fff; color: #222; padding: 48px 52px; box-shadow: 0 2px 14px rgba(0,0,0,.12); font-family: var(--font-sans); line-height: 1.7; }
.rs-head { margin-bottom: 20px; border-bottom: 2px solid #333; padding-bottom: 14px; }
.rs-name { font-size: 28px; font-weight: 700; margin: 0 0 6px; color: #1a1a1a; }
.rs-role { font-size: 14px; color: #444; margin-bottom: 6px; }
.rs-contact { display: flex; flex-wrap: wrap; gap: 8px 18px; font-size: 13px; color: #555; }
.rs-sec { margin-bottom: 18px; }
.rs-h2 { font-size: 15px; font-weight: 700; margin: 0 0 10px; color: #1a1a1a; }
.rs-body { font-size: 13.5px; color: #333; }
.rs-entry { padding: 6px 0; border-bottom: 1px dashed #e3e3e3; }
.rs-entry:last-child { border-bottom: none; }
.rs-entry-head { display: flex; justify-content: space-between; gap: 12px; margin-bottom: 2px; }
.rs-entry-primary { font-weight: 600; }
.rs-entry-rest { color: #666; font-size: 12.5px; white-space: nowrap; }
.rs-detail { white-space: pre-wrap; color: #333; }
.rs-tag { margin: 0 8px 8px 0; }

.tpl-classic .rs-name { color: var(--accent-vermilion); }
.tpl-classic .rs-h2 { border-left: 4px solid var(--accent-vermilion); padding-left: 10px; }
.tpl-minimal .rs-head { text-align: center; }
.tpl-minimal .rs-contact { justify-content: center; }
.tpl-minimal .rs-h2 { border-bottom: 2px solid #222; padding-bottom: 4px; letter-spacing: .08em; }

@media (max-width: 1100px) {
  .resume-wrap, .resume-wrap.single-col { grid-template-columns: 1fr; }
  .resume-list { position: static; }
  .onboard-grid { grid-template-columns: 1fr; }
  .advice-grid { grid-template-columns: 1fr; }
  .advice-cols { grid-template-columns: 1fr; }
}
@media (max-width: 820px) {
  .grid-2, .fields-grid { grid-template-columns: 1fr; }
  .resume-sheet { width: 100%; padding: 28px 22px; min-height: auto; }
}
</style>

<!-- 打印样式（非 scoped：作用到 body 以隐藏其余内容，仅留简历纸张） -->
<style>
@media print {
  body * { visibility: hidden !important; }
  .resume-print-area, .resume-print-area * { visibility: visible !important; }
  .resume-print-area { position: absolute; left: 0; top: 0; width: 100%; }
  .resume-print-area .resume-sheet { width: 100% !important; min-height: auto !important; box-shadow: none !important; padding: 0 12mm !important; }
  .no-print { display: none !important; }
  @page { size: A4; margin: 14mm 0; }
}
</style>
