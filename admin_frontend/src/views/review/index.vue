<template>
  <div class="review-page">
    <div class="stat-grid" style="grid-template-columns:repeat(4,1fr);">
      <div class="card stat-card" @click="filterLevel = ''">
        <div class="stat-value">{{ stats.total }}</div>
        <div class="stat-label">总审核记录</div>
      </div>
      <div class="card stat-card" @click="filterLevel = 'pending'">
        <div class="stat-value" style="color:var(--warning);">{{ stats.pending }}</div>
        <div class="stat-label">待审核</div>
      </div>
      <div class="card stat-card" @click="filterLevel = 'high'">
        <div class="stat-value" style="color:var(--danger);">{{ stats.high }}</div>
        <div class="stat-label">高风险</div>
      </div>
      <div class="card stat-card" @click="filterLevel = 'medium'">
        <div class="stat-value" style="color:var(--warning);">{{ stats.medium }}</div>
        <div class="stat-label">中风险</div>
      </div>
    </div>

    <div style="display:flex;gap:8px;margin-bottom:20px;flex-wrap:wrap;">
      <button v-for="tab in tabs" :key="tab.key" class="btn btn-sm" 
        :class="{ 'btn-primary': filterLevel === tab.key }"
        @click="filterLevel = tab.key">
        {{ tab.label }}
      </button>
    </div>

    <div class="card" style="padding:0;">
      <table class="data-table">
        <thead>
          <tr>
            <th>ID</th>
            <th>风险等级</th>
            <th>违规类别</th>
            <th>消息内容</th>
            <th>分析</th>
            <th>处理状态</th>
            <th>时间</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="record in records" :key="record.id" 
            :style="{background: record.risk_level === 'high' ? 'rgba(194,59,34,0.03)' : ''}">
            <td>{{ record.id }}</td>
            <td>
              <span class="tag" 
                :class="record.risk_level === 'high' ? 'tag-danger' : record.risk_level === 'medium' ? 'tag-warning' : record.risk_level === 'low' ? 'tag-info' : ''">
                {{ riskLabels[record.risk_level] || record.risk_level }}
              </span>
            </td>
            <td style="font-size:13px;">{{ record.risk_category || '-' }}</td>
            <td style="max-width:200px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-family:var(--font-sans);font-size:13px;">
              {{ record.content || '-' }}
            </td>
            <td style="max-width:150px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:13px;color:var(--text-tertiary);">
              {{ record.analysis || '-' }}
            </td>
            <td>
              <span v-if="record.reviewed" style="color:var(--success);font-size:13px;">已处理</span>
              <span v-else style="color:var(--warning);font-size:13px;">待审核</span>
            </td>
            <td style="font-size:13px;color:var(--text-tertiary);">{{ formatDate(record.created_at) }}</td>
            <td>
              <template v-if="!record.reviewed">
                <button class="btn btn-text btn-sm" style="color:var(--success);" @click="takeAction(record.id, 'ignore')">通过</button>
                <button class="btn btn-text btn-sm" style="color:var(--warning);" @click="takeAction(record.id, 'warn')">警告</button>
                <button class="btn btn-text btn-sm" style="color:var(--danger);" @click="takeAction(record.id, 'mute')">禁言</button>
                <button class="btn btn-text btn-sm" style="color:var(--danger);" @click="takeAction(record.id, 'ban')">封号</button>
              </template>
              <span v-else style="font-size:13px;color:var(--text-tertiary);font-family:var(--font-sans);">
                {{ actionLabels[record.action_taken] || record.action_taken }}
              </span>
            </td>
          </tr>
          <tr v-if="records.length === 0">
            <td colspan="8" style="text-align:center;padding:48px;color:var(--text-tertiary);">暂无审核记录</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, watch, onMounted } from 'vue'
import api from '../../api'
import { formatBeijingTime } from '../../utils/time'

const records = ref<any[]>([])
const filterLevel = ref('')
const stats = ref({ total: 0, pending: 0, high: 0, medium: 0, low: 0 })

async function fetchStats() {
  try {
    const res: any = await api.get('/api/v1/moderation/stats')
    const data = res.data || {}
    // risk_levels is a dict like {"normal":2,"low":1} — map to flat fields
    const rl = data.risk_levels || {}
    stats.value = {
      total: data.total || 0,
      pending: data.pending || 0,
      high: rl.high || 0,
      medium: rl.medium || 0,
      low: rl.low || 0,
    }
  } catch {}

}

const tabs = [
  { key: '', label: '全部' },
  { key: 'pending', label: '待审核' },
  { key: 'high', label: '高风险' },
  { key: 'medium', label: '中风险' },
  { key: 'low', label: '低风险' },
]

const riskLabels: Record<string, string> = {
  normal: '正常', low: '低风险', medium: '中风险', high: '高风险',
}

const actionLabels: Record<string, string> = {
  ignore: '已通过', warn: '已警告', mute: '已禁言', ban: '已封号',
}

async function fetchRecords() {
  try {
    let url = '/api/v1/moderation/records'
    const params: any = { page: 1, page_size: 50 }
    if (filterLevel.value === 'pending') {
      url = '/api/v1/moderation/records/pending'
    } else if (filterLevel.value) {
      params.risk_level = filterLevel.value
    }
    const res: any = await api.get(url, { params })
    records.value = res.data?.items || res.data || []
  } catch { records.value = [] }
}

async function takeAction(recordId: number, action: string) {
  try {
    await api.post(`/api/v1/moderation/records/${recordId}/action`, { action })
    fetchRecords()
    fetchStats()
  } catch {}
}

function formatDate(d: string) { return formatBeijingTime(d) }

watch(filterLevel, fetchRecords)
onMounted(() => { fetchRecords(); fetchStats() })
</script>
