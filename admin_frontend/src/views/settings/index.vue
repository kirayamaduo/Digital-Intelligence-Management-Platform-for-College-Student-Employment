<template>
  <div class="settings-page">
    <!-- 系统设置 -->
    <div class="card">
      <div class="card-header">
        <span class="card-title">系统设置</span>
      </div>
      <form @submit.prevent="saveSettings">
        <div class="form-group">
          <label class="form-label">系统名称</label>
          <input v-model="settings.system_name" class="form-input" />
        </div>
        <div class="form-group">
          <label class="form-label">默认AI模型</label>
          <select v-model="settings.api_provider" class="form-input">
            <option value="deepseek">DeepSeek</option>
            <option value="kimi">Kimi (Moonshot)</option>
          </select>
        </div>
        <div class="form-group">
          <label class="form-label">模型名称</label>
          <input v-model="settings.api_model" class="form-input" placeholder="如 deepseek-chat" />
        </div>
        <div class="form-group">
          <label class="form-label">爬虫超时（秒）</label>
          <input v-model.number="settings.scraper_timeout" type="number" class="form-input" />
        </div>
        <button type="submit" class="btn btn-primary">保存设置</button>
        <span v-if="saved" style="margin-left:12px;color:var(--success);font-size:13px;">✓ 已保存</span>
      </form>
    </div>

    <!-- 群组匹配规则 -->
    <div class="card" style="margin-top:24px;">
      <div class="card-header">
        <span class="card-title">群组智能匹配规则</span>
      </div>
      <form @submit.prevent="saveMatchingRules">
        <div class="form-group">
          <label class="form-label">启用自动匹配</label>
          <div style="display:flex;align-items:center;gap:12px;">
            <button type="button" class="btn btn-sm" :class="{'btn-primary': matching.enabled}" @click="matching.enabled = !matching.enabled">
              {{ matching.enabled ? '已启用' : '已禁用' }}
            </button>
            <span style="font-size:13px;color:var(--text-tertiary);">
              根据用户画像自动推荐匹配群组
            </span>
          </div>
        </div>
        <div class="form-group">
          <label class="form-label">匹配维度（多选）</label>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button v-for="tag in allTags" :key="tag" type="button"
              class="tag" :class="{'tag-info': matching.matchTags.includes(tag)}"
              :style="{cursor:'pointer'}"
              @click="toggleTag(tag)">
              {{ tagLabels[tag] || tag }}
            </button>
          </div>
        </div>
        <button type="submit" class="btn btn-primary">保存匹配规则</button>
        <span v-if="matchSaved" style="margin-left:12px;color:var(--success);font-size:13px;">✓ 已保存</span>
      </form>
    </div>

    <!-- 技能管理 -->
    <div class="card" style="margin-top:24px;">
      <div class="card-header">
        <span class="card-title">已注册技能 (Skills)</span>
      </div>
      <table class="data-table">
        <thead>
          <tr><th>技能名称</th><th>描述</th><th>参数</th></tr>
        </thead>
        <tbody>
          <tr v-for="skill in skills" :key="skill.name">
            <td><code style="font-family:var(--font-sans);font-size:13px;">{{ skill.name }}</code></td>
            <td style="font-size:13px;">{{ skill.description }}</td>
            <td>
              <span v-if="skill.parameters?.properties" style="font-size:12px;color:var(--text-tertiary);font-family:var(--font-sans);">
                {{ Object.keys(skill.parameters.properties).join(', ') }}
              </span>
              <span v-else style="font-size:12px;color:var(--text-tertiary);">无参数</span>
            </td>
          </tr>
          <tr v-if="skills.length === 0">
            <td colspan="3" style="text-align:center;padding:32px;color:var(--text-tertiary);">暂无注册技能</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 系统日志 -->
    <div class="card" style="margin-top:24px;">
      <div class="card-header">
        <span class="card-title">采集任务日志</span>
      </div>
      <table class="data-table">
        <thead>
          <tr><th>任务ID</th><th>状态</th><th>发现/插入</th><th>错误信息</th><th>时间</th></tr>
        </thead>
        <tbody>
          <tr v-for="log in logs" :key="log.id">
            <td>{{ log.id }}</td>
            <td>
              <span class="status-dot" :class="log.status === 'success' ? '' : 'danger'"></span>
              {{ log.status }}
            </td>
            <td>{{ log.records_found }}/{{ log.records_inserted }}</td>
            <td style="max-width:200px;overflow:hidden;text-overflow:ellipsis;font-size:13px;">{{ log.error_message || '-' }}</td>
            <td style="font-size:13px;color:var(--text-tertiary);">{{ log.started_at?.slice(0,16) || '-' }}</td>
          </tr>
          <tr v-if="logs.length === 0">
            <td colspan="5" style="text-align:center;padding:32px;color:var(--text-tertiary);">暂无采集日志</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import api from '../../api'

const settings = ref({
  system_name: '',
  api_provider: 'deepseek',
  api_model: 'deepseek-chat',
  scraper_timeout: 30,
})
const saved = ref(false)

const allTags = ['target_city', 'target_position', 'major', 'current_stage']
const tagLabels: Record<string, string> = {
  target_city: '目标城市',
  target_position: '目标岗位',
  major: '专业',
  current_stage: '当前阶段',
}
const matching = ref({ enabled: true, matchTags: ['target_city', 'target_position', 'major'] })
const matchSaved = ref(false)

const skills = ref<any[]>([])
const logs = ref<any[]>([])

async function fetchSettings() {
  try {
    const res: any = await api.get('/api/v1/admin/settings')
    settings.value = { ...settings.value, ...res.data }
  } catch {}
}

async function fetchSkills() {
  try { const res: any = await api.get('/api/v1/admin/skills'); skills.value = res.data || [] } catch {}
}

async function fetchLogs() {
  try { const res: any = await api.get('/api/v1/admin/logs'); logs.value = res.data || [] } catch {}
}

async function saveSettings() {
  try {
    await api.put('/api/v1/admin/settings', { settings: settings.value })
    saved.value = true
    setTimeout(() => saved.value = false, 2000)
  } catch {}
}

function toggleTag(tag: string) {
  const idx = matching.value.matchTags.indexOf(tag)
  if (idx >= 0) matching.value.matchTags.splice(idx, 1)
  else matching.value.matchTags.push(tag)
}

async function saveMatchingRules() {
  try {
    await api.put('/api/v1/admin/matching-rules', {
      enabled: matching.value.enabled,
      match_tags: matching.value.matchTags,
    })
    matchSaved.value = true
    setTimeout(() => matchSaved.value = false, 2000)
  } catch {}
}

onMounted(() => {
  fetchSettings()
  fetchSkills()
  fetchLogs()
})
</script>
