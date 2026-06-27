<template>
  <div class="query-logs-page">
    <h2 class="section-title">智能问数日志</h2>
    <p class="muted" style="margin-bottom:16px;font-size:13px;">
      查看全站用户的自然语言问数记录、生成 SQL 与执行结果（管理员 FR-QUERY-007）。
    </p>

    <div class="card" style="padding:0;">
      <table class="data-table">
        <thead>
          <tr>
            <th>ID</th>
            <th>用户</th>
            <th>问题</th>
            <th>模式</th>
            <th>图表</th>
            <th>状态</th>
            <th>时间</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in items" :key="item.id" style="cursor:pointer;" @click="selected = item">
            <td>{{ item.id }}</td>
            <td>{{ item.user_id }}</td>
            <td style="max-width:220px;">{{ item.question }}</td>
            <td>
              <span class="tag" :class="item.generated_sql?.includes('LIKE :keyword') ? 'tag-warning' : 'tag-info'">
                {{ item.generated_sql ? 'SQL' : '-' }}
              </span>
            </td>
            <td>{{ item.chart_type || '-' }}</td>
            <td>
              <span class="tag" :class="item.status === 'success' ? 'tag-success' : 'tag-danger'">{{ item.status }}</span>
            </td>
            <td class="muted" style="font-size:12px;">{{ formatTime(item.created_at) }}</td>
          </tr>
          <tr v-if="!items.length">
            <td colspan="7" style="text-align:center;padding:48px;color:var(--text-tertiary);">暂无问数记录</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="selected" class="card" style="margin-top:20px;">
      <div class="card-header">
        <span class="card-title">详情 #{{ selected.id }}</span>
        <button class="btn btn-text btn-sm" @click="selected = null">关闭</button>
      </div>
      <p><strong>问题：</strong>{{ selected.question }}</p>
      <div class="sql-block" v-if="selected.generated_sql">{{ selected.generated_sql }}</div>
      <p v-if="selected.explanation"><strong>解释：</strong>{{ selected.explanation }}</p>
      <p v-if="selected.error_message" style="color:var(--danger);"><strong>错误：</strong>{{ selected.error_message }}</p>
    </div>

    <div class="row" style="margin-top:16px;gap:8px;">
      <button class="btn btn-sm" :disabled="page <= 1" @click="load(page - 1)">上一页</button>
      <span class="muted" style="font-size:13px;">第 {{ page }} 页 · 共 {{ total }} 条</span>
      <button class="btn btn-sm" :disabled="page * pageSize >= total" @click="load(page + 1)">下一页</button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import api from '../../api'

const items = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const selected = ref<any>(null)

function formatTime(t?: string) {
  if (!t) return '-'
  const d = new Date(t)
  return Number.isNaN(d.getTime()) ? t : d.toLocaleString('zh-CN', { hour12: false })
}

async function load(p = 1) {
  page.value = p
  try {
    const res: any = await api.get('/api/v1/query/logs', { params: { page: p, page_size: pageSize } })
    items.value = res.data?.items || []
    total.value = res.data?.total || 0
  } catch {
    items.value = []
  }
}

onMounted(() => load(1))
</script>

<style scoped>
.sql-block {
  background: var(--bg-secondary, #f5f5f5);
  padding: 12px;
  border-radius: 6px;
  font-family: monospace;
  font-size: 12px;
  margin: 8px 0;
  overflow-x: auto;
}
</style>
