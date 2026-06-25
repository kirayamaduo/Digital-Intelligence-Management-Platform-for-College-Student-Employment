<template>
  <div class="users-page">
    <div class="card" style="padding:0;">
      <table class="data-table">
        <thead>
          <tr>
            <th>ID</th>
            <th>用户名</th>
            <th>邮箱</th>
            <th>角色</th>
            <th>状态</th>
            <th>专业</th>
            <th>目标岗位</th>
            <th>注册时间</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="user in users" :key="user.id">
            <td>{{ user.id }}</td>
            <td><strong>{{ user.username }}</strong></td>
            <td>{{ user.email }}</td>
            <td>
              <span class="tag" :class="user.role === 'admin' ? 'tag-info' : ''">
                {{ user.role === 'admin' ? '管理员' : '用户' }}
              </span>
            </td>
            <td>
              <span class="status-dot" :class="user.status === 'active' ? '' : 'inactive'"></span>
              {{ user.status === 'active' ? '正常' : user.status === 'disabled' ? '禁用' : '封禁' }}
            </td>
            <td>{{ user.major || '-' }}</td>
            <td>{{ user.target_position || '-' }}</td>
            <td style="font-size:13px;color:var(--text-tertiary)">{{ formatDate(user.created_at) }}</td>
            <td>
              <button class="btn btn-text btn-sm" @click="editUser(user)">编辑</button>
              <button 
                class="btn btn-text btn-sm" 
                :style="{color: user.status === 'active' ? 'var(--warning)' : 'var(--success)'}"
                @click="toggleStatus(user)"
              >
                {{ user.status === 'active' ? '禁用' : '启用' }}
              </button>
            </td>
          </tr>
        </tbody>
      </table>
      <div style="padding:16px;display:flex;justify-content:space-between;align-items:center;border-top:1px solid var(--border-light);">
        <span style="font-size:13px;color:var(--text-tertiary);font-family:var(--font-sans);">
          共 {{ total }} 条
        </span>
        <div style="display:flex;gap:8px;">
          <button class="btn btn-sm" :disabled="page <= 1" @click="page--; fetchUsers()">上一页</button>
          <span style="padding:6px 12px;font-size:13px;font-family:var(--font-sans);color:var(--text-secondary);">第 {{ page }} / {{ totalPages }} 页</span>
          <button class="btn btn-sm" :disabled="page >= totalPages" @click="page++; fetchUsers()">下一页</button>
        </div>
      </div>
    </div>

    <!-- 编辑对话框 -->
    <div v-if="showDialog" class="dialog-overlay" @click.self="showDialog = false">
      <div class="card" style="width:480px;margin:auto;position:relative;top:50%;transform:translateY(-50%);">
        <div class="card-header">
          <span class="card-title">编辑用户 - {{ editingUser?.username }}</span>
          <button class="btn btn-text" @click="showDialog = false">关闭</button>
        </div>
        <form @submit.prevent="saveUser">
          <div class="form-group">
            <label class="form-label">昵称</label>
            <input v-model="editForm.nickname" class="form-input" />
          </div>
          <div class="form-group">
            <label class="form-label">邮箱</label>
            <input v-model="editForm.email" class="form-input" />
          </div>
          <div class="form-group">
            <label class="form-label">专业</label>
            <input v-model="editForm.major" class="form-input" placeholder="如：计算机科学与技术" />
          </div>
          <div class="form-group">
            <label class="form-label">目标岗位</label>
            <input v-model="editForm.target_position" class="form-input" placeholder="如：前端开发工程师" />
          </div>
          <div class="form-group">
            <label class="form-label">目标城市</label>
            <input v-model="editForm.target_city" class="form-input" placeholder="如：成都" />
          </div>
          <div style="display:flex;gap:12px;justify-content:flex-end;margin-top:24px;">
            <button type="button" class="btn" @click="showDialog = false">取消</button>
            <button type="submit" class="btn btn-primary">保存</button>
          </div>
        </form>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import api from '../../api'
import type { User } from '../../types'

const users = ref<User[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 15

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))

const showDialog = ref(false)
const editingUser = ref<User | null>(null)
const editForm = ref({
  nickname: '',
  email: '',
  major: '',
  target_position: '',
  target_city: '',
})

async function fetchUsers() {
  try {
    const res: any = await api.get('/api/v1/users', { params: { page: page.value, page_size: pageSize } })
    users.value = res.data.items || []
    total.value = res.data.total || 0
  } catch {
    users.value = []
    total.value = 0
  }
}

function editUser(user: User) {
  editingUser.value = user
  editForm.value = {
    nickname: user.nickname || '',
    email: user.email || '',
    major: user.major || '',
    target_position: user.target_position || '',
    target_city: user.target_city || '',
  }
  showDialog.value = true
}

async function saveUser() {
  if (!editingUser.value) return
  try {
    await api.put(`/api/v1/users/${editingUser.value.id}`, editForm.value)
    showDialog.value = false
    fetchUsers()
  } catch {}
}

async function toggleStatus(user: User) {
  const newStatus = user.status === 'active' ? 'disabled' : 'active'
  try {
    await api.put(`/api/v1/users/${user.id}/status`, { status: newStatus })
    fetchUsers()
  } catch {}
}

function formatDate(dateStr: string) {
  if (!dateStr) return '-'
  return dateStr.slice(0, 10)
}

onMounted(fetchUsers)
</script>
