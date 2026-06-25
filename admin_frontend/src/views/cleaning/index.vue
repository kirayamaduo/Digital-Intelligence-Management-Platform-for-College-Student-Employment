<template>
  <div class="cleaning-page page-container">
    <!-- 清洗统计概览 -->
    <h2 class="section-title">清洗统计概览</h2>
    <div class="stat-grid">
      <div class="card stat-card">
        <div class="stat-value">{{ stats.total_raw }}</div>
        <div class="stat-label">原始记录数</div>
      </div>
      <div class="card stat-card">
        <div class="stat-value">{{ stats.processed }}</div>
        <div class="stat-label">已处理数</div>
      </div>
      <div class="card stat-card">
        <div class="stat-value">{{ stats.total_cleaned }}</div>
        <div class="stat-label">清洗后记录数</div>
      </div>
      <div class="card stat-card">
        <div class="stat-value">{{ (stats.categories || []).length }}</div>
        <div class="stat-label">岗位分类</div>
      </div>
    </div>

    <!-- 清洗预览 -->
    <h2 class="section-title">清洗预览</h2>
    <div class="card">
      <div class="card-header">
        <span class="card-title">数据清洗预览</span>
      </div>
      <div class="preview-form-grid">
        <div class="form-group">
          <label class="form-label">标题</label>
          <input v-model="previewForm.title" class="form-input" placeholder="如：Java开发工程师" />
        </div>
        <div class="form-group">
          <label class="form-label">公司</label>
          <input v-model="previewForm.company" class="form-input" placeholder="如：字节跳动" />
        </div>
        <div class="form-group">
          <label class="form-label">薪资文本</label>
          <input v-model="previewForm.salary_text" class="form-input" placeholder="15K-25K" />
        </div>
        <div class="form-group">
          <label class="form-label">城市</label>
          <input v-model="previewForm.city" class="form-input" placeholder="成都市" />
        </div>
        <div class="form-group">
          <label class="form-label">学历</label>
          <input v-model="previewForm.education" class="form-input" placeholder="大学本科" />
        </div>
      </div>
      <button class="btn btn-primary" @click="previewClean">预览清洗</button>

      <div v-if="previewResult" class="preview-result">
        <table class="data-table">
          <thead>
            <tr>
              <th>字段</th>
              <th>原始值</th>
              <th>清洗后</th>
              <th>说明</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(item, i) in previewResult" :key="i">
              <td><strong>{{ item.title }}</strong></td>
              <td class="raw-value">{{ previewForm.salary_text }} / {{ previewForm.city }} / {{ previewForm.education }}</td>
              <td>
                <span v-if="item.salary_display" class="tag tag-success">{{ item.salary_display }}</span>
                <span v-if="item.city" class="tag tag-info">{{ item.city }}</span>
                <span v-if="item.education" class="tag">{{ item.education }}</span>
                <span v-if="item.category" class="tag">{{ item.category }}</span>
              </td>
              <td class="change-note">{{ item.changes?.slice(0, 2).join('; ') || '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- 清洗管道 -->
    <h2 class="section-title">清洗管道</h2>
    <div class="card">
      <div class="card-header">
        <span class="card-title">运行清洗管道</span>
        <button class="btn btn-primary" @click="runCleaning" :disabled="running">
          {{ running ? '清洗中...' : '运行清洗管道' }}
        </button>
      </div>

      <div v-if="cleanResult" class="clean-result-stats">
        <div class="stat-card">
          <div class="stat-value">{{ cleanResult.total }}</div>
          <div class="stat-label">总处理</div>
        </div>
        <div class="stat-card">
          <div class="stat-value">{{ cleanResult.cleaned }}</div>
          <div class="stat-label">清洗入库</div>
        </div>
        <div class="stat-card">
          <div class="stat-value">{{ cleanResult.duplicates_skipped }}</div>
          <div class="stat-label">重复跳过</div>
        </div>
        <div class="stat-card">
          <div class="stat-value">{{ cleanResult.errors }}</div>
          <div class="stat-label">错误</div>
        </div>
      </div>

      <div v-if="cleanResult?.samples?.length">
        <table class="data-table">
          <thead>
            <tr>
              <th>标题</th>
              <th>公司</th>
              <th>薪资</th>
              <th>城市</th>
              <th>学历</th>
              <th>分类</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(s, i) in cleanResult.samples" :key="i">
              <td>{{ s.title }}</td>
              <td>{{ s.company }}</td>
              <td><span class="tag tag-success">{{ s.salary_display }}</span></td>
              <td>{{ s.city }}</td>
              <td>{{ s.education }}</td>
              <td><span class="tag tag-info">{{ s.category }}</span></td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- 城市与岗位分类分布 -->
    <div class="dist-grid">
      <div class="card">
        <div class="card-header">
          <span class="card-title">按城市分布</span>
        </div>
        <table class="data-table">
          <thead>
            <tr><th>城市</th><th>数量</th></tr>
          </thead>
          <tbody>
            <tr v-for="c in stats.cities" :key="c.city">
              <td>{{ c.city }}</td>
              <td>{{ c.count }}</td>
            </tr>
            <tr v-if="!stats.cities?.length">
              <td colspan="2" class="empty-cell">暂无数据</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="card">
        <div class="card-header">
          <span class="card-title">按岗位分类</span>
        </div>
        <table class="data-table">
          <thead>
            <tr><th>分类</th><th>数量</th></tr>
          </thead>
          <tbody>
            <tr v-for="c in stats.categories" :key="c.category">
              <td>{{ c.category || '未分类' }}</td>
              <td>{{ c.count }}</td>
            </tr>
            <tr v-if="!stats.categories?.length">
              <td colspan="2" class="empty-cell">暂无数据</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import api from '../../api'

const stats = ref<any>({
  total_raw: 0,
  processed: 0,
  total_cleaned: 0,
  cities: [],
  categories: [],
})

const previewForm = reactive({
  title: '',
  company: '',
  salary_text: '',
  city: '',
  education: '',
})

const previewResult = ref<any>(null)
const cleanResult = ref<any>(null)
const running = ref(false)

async function fetchStats() {
  try {
    const res: any = await api.get('/api/v1/datacollection/cleaning/stats')
    stats.value = res.data || stats.value
  } catch {
    // API not available
  }
}

async function previewClean() {
  try {
    const res: any = await api.post('/api/v1/datacollection/cleaning/preview', {
      records: [{ ...previewForm }],
    })
    previewResult.value = res.data || []
  } catch {
    // API not available
  }
}

async function runCleaning() {
  running.value = true
  try {
    const res: any = await api.post('/api/v1/datacollection/cleaning/run', {})
    cleanResult.value = res.data
    fetchStats()
  } catch {
    // API not available
  }
  running.value = false
}

onMounted(() => {
  fetchStats()
})
</script>

<style scoped>
.preview-form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr 1fr 1fr 1fr;
  gap: 12px;
  margin-bottom: 16px;
}

.preview-form-grid .form-group {
  margin: 0;
}

.preview-result {
  margin-top: 20px;
}

.raw-value {
  color: var(--text-tertiary);
  font-size: 13px;
}

.change-note {
  font-size: 12px;
  color: var(--text-tertiary);
}

.clean-result-stats {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
  margin-bottom: 20px;
}

.clean-result-stats .stat-card {
  padding: 16px;
  text-align: center;
}

.dist-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 24px;
  margin-top: 20px;
}

.empty-cell {
  text-align: center;
  color: var(--text-tertiary);
  padding: 48px;
}

@media (max-width: 900px) {
  .preview-form-grid {
    grid-template-columns: 1fr 1fr;
  }
  .dist-grid {
    grid-template-columns: 1fr;
  }
  .clean-result-stats {
    grid-template-columns: repeat(2, 1fr);
  }
}
</style>
