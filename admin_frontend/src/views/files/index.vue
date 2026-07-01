<template>
  <div class="files-page">
    <h2 class="section-title">文件管理</h2>
    <p class="muted" style="margin:-6px 0 18px;font-size:13px;">
      聊天与上传文件按内容哈希去重存储，同一份内容只保留一份磁盘副本，重复上传只累加引用次数。
    </p>

    <div class="stat-grid" style="margin-bottom:24px;">
      <div class="card stat-card">
        <div class="stat-value">{{ stats.total_files }}</div>
        <div class="stat-label">去重后文件数</div>
      </div>
      <div class="card stat-card">
        <div class="stat-value">{{ stats.total_references }}</div>
        <div class="stat-label">总引用次数</div>
      </div>
      <div class="card stat-card">
        <div class="stat-value">{{ formatSize(stats.stored_bytes) }}</div>
        <div class="stat-label">实际占用空间</div>
      </div>
      <div class="card stat-card">
        <div class="stat-value" style="color:var(--accent-sage,#6b8e6b);">{{ formatSize(stats.saved_bytes) }}</div>
        <div class="stat-label">去重节省空间 · {{ stats.dedup_ratio }}%</div>
      </div>
    </div>

    <div class="card">
      <div class="card-header" style="display:flex;justify-content:space-between;align-items:center;">
        <span class="card-title">文件列表</span>
        <div class="row" style="gap:8px;">
          <select v-model="category" class="form-input" style="width:120px;" @change="load">
            <option value="">全部类型</option>
            <option value="file">文档/压缩包</option>
            <option value="image">图片</option>
          </select>
          <button class="btn btn-sm" @click="load">刷新</button>
        </div>
      </div>
      <div v-if="!items.length" class="empty-state">暂无上传文件</div>
      <table v-else class="data-table">
        <thead>
          <tr>
            <th>文件名</th><th>类型</th><th>大小</th><th>引用</th><th>上传者</th><th>时间</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="f in items" :key="f.id">
            <td style="max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">
              <a :href="f.url" target="_blank" rel="noopener">{{ f.name || '(未命名)' }}</a>
            </td>
            <td><span class="tag" :class="f.category === 'image' ? 'tag-info' : 'tag-default'">{{ f.category === 'image' ? '图片' : '文件' }}</span></td>
            <td>{{ formatSize(f.size) }}</td>
            <td><strong :style="f.ref_count > 1 ? 'color:var(--accent-sage,#6b8e6b);' : ''">×{{ f.ref_count }}</strong></td>
            <td>{{ f.uploader }}</td>
            <td class="muted" style="font-size:12px;white-space:nowrap;">{{ formatTime(f.created_at) }}</td>
            <td><button class="btn btn-text btn-sm" style="color:var(--danger);" @click="remove(f)">删除</button></td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import api from '../../api'

const stats = ref({ total_files: 0, total_references: 0, stored_bytes: 0, saved_bytes: 0, dedup_ratio: 0 })
const items = ref<any[]>([])
const category = ref('')

function formatSize(bytes: number) {
  const n = Number(bytes) || 0
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`
  return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`
}

function formatTime(t: string) {
  if (!t) return '—'
  const d = new Date(t)
  return Number.isNaN(d.getTime()) ? t : d.toLocaleString('zh-CN', { hour12: false, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

async function load() {
  try {
    const [s, l]: any = await Promise.all([
      api.get('/api/v1/admin/files/stats'),
      api.get('/api/v1/admin/files', { params: category.value ? { category: category.value } : {} }),
    ])
    stats.value = s.data || stats.value
    items.value = l.data?.items || []
  } catch { /* ignore */ }
}

async function remove(f: any) {
  if (!confirm(`确认删除「${f.name}」？该文件被引用 ${f.ref_count} 次，删除后相关消息将无法下载。`)) return
  try {
    await api.delete(`/api/v1/admin/files/${f.id}`)
    await load()
  } catch (e: any) {
    alert(e?.message || '删除失败')
  }
}

onMounted(load)
</script>

<style scoped>
.data-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.data-table th, .data-table td { padding: 10px 12px; border-bottom: 1px solid var(--border-light); text-align: left; }
.data-table th { font-size: 12px; color: var(--text-tertiary); font-weight: 600; }
.tag-default { background: var(--bg-tertiary); color: var(--text-secondary); }
</style>
