<template>
  <div class="bs-page" v-loading="loading">
    <div class="bs-title">
      <el-icon><FolderOpened /></el-icon>文件与索引
      <small>上传目录 / 封面目录 / 本地向量库持久化文件</small>
      <span class="grow"></span>
      <el-button size="small" @click="load"><el-icon><Refresh /></el-icon>&nbsp;刷新</el-button>
    </div>

    <div class="kpi-grid">
      <div class="kpi"><div class="num">{{ dirs.upload?.files ?? 0 }}</div><div class="label">上传文件数</div><div class="bs-sub">{{ dirs.upload?.sizeKb ?? 0 }} KB</div></div>
      <div class="kpi"><div class="num">{{ dirs.image?.files ?? 0 }}</div><div class="label">识图图片</div><div class="bs-sub">{{ dirs.image?.sizeKb ?? 0 }} KB</div></div>
      <div class="kpi"><div class="num">{{ dirs.cover?.files ?? 0 }}</div><div class="label">封面文件</div><div class="bs-sub">{{ dirs.cover?.sizeKb ?? 0 }} KB</div></div>
      <div class="kpi"><div class="num">{{ vector.docs ?? 0 }}</div><div class="label">向量文档数</div><div class="bs-sub">{{ vector.dim ?? 0 }} 维</div></div>
      <div class="kpi"><div class="num">{{ vector.persisted ? '已落盘' : '未落盘' }}</div><div class="label">索引状态</div><div class="bs-sub">{{ vector.path }}</div></div>
    </div>

    <div class="row mt14">
      <section class="bs-card">
        <h4 class="sub">目录与外链</h4>
        <el-descriptions :column="1" size="small" border>
          <el-descriptions-item label="上传目录">{{ dirs.upload?.path || '—' }}</el-descriptions-item>
          <el-descriptions-item label="图片目录">{{ dirs.image?.path || '—' }}</el-descriptions-item>
          <el-descriptions-item label="封面目录">{{ dirs.cover?.path || '—' }}</el-descriptions-item>
          <el-descriptions-item label="向量库文件">{{ vector.path || '—' }}</el-descriptions-item>
          <el-descriptions-item label="Embedding 引擎">{{ vector.engine || '—' }}</el-descriptions-item>
          <el-descriptions-item label="单图上限">{{ dirs.maxImageMb ?? '—' }} MB</el-descriptions-item>
          <el-descriptions-item label="外链前缀">{{ dirs.serverHost || '—' }}</el-descriptions-item>
        </el-descriptions>
        <el-alert class="mt10" type="warning" :closable="false" show-icon
                  title="部署时请把 SERVER_HOST 改成真实域名/IP，否则封面与图片外链会指向 127.0.0.1" />

        <h4 class="sub mt14">索引维护</h4>
        <div class="bs-flex">
          <el-button type="primary" :loading="reindexing" @click="reindex">
            <el-icon><RefreshRight /></el-icon>&nbsp;全量重建向量索引
          </el-button>
          <el-button :loading="cover.running" type="success" @click="fetchAll">
            <el-icon><Picture /></el-icon>&nbsp;批量抓取网络封面
          </el-button>
          <el-input-number v-model="coverLimit" :min="1" :max="500" size="small" style="width: 120px" />
          <span class="bs-sub">本（并发 3，每本间隔 0.2s，失败重试一次）</span>
        </div>
      </section>

      <section class="bs-card">
        <h4 class="sub">封面抓取进度</h4>
        <el-progress :percentage="coverPct" :indeterminate="cover.running && !cover.total" :stroke-width="12" />
        <div class="bs-flex mt10" style="flex-wrap: wrap">
          <el-tag size="small" :type="cover.running ? 'warning' : 'success'">{{ cover.running ? '进行中' : '空闲' }}</el-tag>
          <el-tag size="small" effect="plain">{{ cover.done }}/{{ cover.total }}</el-tag>
          <el-tag size="small" type="success" effect="plain">成功 {{ cover.success }}</el-tag>
          <el-tag size="small" type="danger" effect="plain">失败 {{ cover.failed }}</el-tag>
          <!-- 修复 DEF-034：把跳过数量与耗时一并回显，能区分“没抓到”和“全部失败” -->
          <el-tag size="small" type="info" effect="plain">跳过 {{ cover.skip || 0 }}</el-tag>
          <el-tag v-if="cover.durationSec" size="small" effect="plain">耗时 {{ cover.durationSec }}s</el-tag>
          <span class="bs-sub">{{ cover.current || '' }}</span>
        </div>

        <div v-if="errorRows.length" class="mt10">
          <b class="sub-title">失败原因分布</b>
          <div class="bs-flex mt10" style="flex-wrap: wrap">
            <el-tag v-for="e in errorRows" :key="e.name" size="small" type="danger" effect="plain">
              {{ e.name }} × {{ e.value }}
            </el-tag>
          </div>
        </div>
        <el-table v-if="(cover.failedBooks || []).length" :data="cover.failedBooks" size="small" class="mt10" max-height="150">
          <el-table-column label="ID" prop="bookId" width="60" />
          <el-table-column label="书名" prop="title" show-overflow-tooltip />
          <el-table-column label="原因" prop="reason" width="160" show-overflow-tooltip />
        </el-table>
        <div v-else-if="!cover.running && cover.total && cover.failed" class="bs-sub mt10">本次失败书目未留存明细，请查看下方日志</div>

        <pre class="logs">{{ (cover.logs || []).slice(-14).join('\n') || '暂无抓取日志' }}</pre>

        <h4 class="sub mt14">上传测试（POST /files/upload）</h4>
        <el-upload :show-file-list="false" :before-upload="upload" accept="image/*" drag>
          <el-icon size="34" color="#9aa6b8"><UploadFilled /></el-icon>
          <div class="el-upload__text">拖拽或点击上传图片，返回可访问外链</div>
        </el-upload>
        <div v-if="uploaded.url" class="mt10">
          <img class="preview" :src="uploaded.url" alt="上传结果" />
          <div class="bs-sub">{{ uploaded.path }} · {{ (uploaded.size / 1024).toFixed(1) }} KB</div>
          <el-input :model-value="uploaded.url" size="small" readonly class="mt10" />
        </div>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { FolderOpened, Refresh, RefreshRight, Picture, UploadFilled } from '@element-plus/icons-vue'
import { bookApi, fileApi } from '@/api'

const loading = ref(false)
const reindexing = ref(false)
const dirs = reactive({})
const vector = reactive({})
const coverLimit = ref(50)
const uploaded = reactive({ url: '', path: '', size: 0 })
const cover = reactive({
  running: false, total: 0, done: 0, success: 0, failed: 0, skip: 0, current: '',
  durationSec: 0, errors: {}, failedBooks: [], logs: []
})
let timer = null

const coverPct = computed(() => (cover.total ? Math.round((cover.done / cover.total) * 100) : 0))
const errorRows = computed(() =>
  Object.entries(cover.errors || {}).map(([name, value]) => ({ name, value }))
)

async function load() {
  loading.value = true
  try {
    // 修复 DEF-021：三个无依赖接口并行，不再串行等待
    const [d, v, c] = await Promise.all([
      fileApi.dirs(), bookApi.vectorStats(), bookApi.coverStatus().catch(() => ({}))
    ])
    Object.assign(dirs, d || {})
    Object.assign(vector, v || {})
    Object.assign(cover, c || {})
  } catch {
    /* 修复 DEF-016：拦截器已提示 */
  } finally {
    loading.value = false
  }
}

async function reindex() {
  reindexing.value = true
  try {
    const stats = await bookApi.reindex()
    Object.assign(vector, stats)
    ElMessage.success(`重建完成：${stats.indexed}/${stats.total} 本，${stats.dim} 维`)
  } catch {
    /* 拦截器已提示 */
  } finally {
    reindexing.value = false
  }
}

async function fetchAll() {
  try {
    await bookApi.fetchAllCover(coverLimit.value, 0)
    cover.running = true
    poll()
  } catch {
    /* 拦截器已提示 */
  }
}

function poll() {
  clearInterval(timer)
  timer = setInterval(async () => {
    const job = await bookApi.coverStatus().catch(() => null)
    if (!job) return clearInterval(timer)
    Object.assign(cover, job)
    if (!job.running) {
      clearInterval(timer)
      // 修复 DEF-034：有失败时不再统一报“成功”，而是把原因条数一并说出
      const reasons = Object.keys(job.errors || {}).slice(0, 3).join(' / ')
      if (job.failed) {
        ElMessage.warning(`封面抓取结束：成功 ${job.success || 0}，失败 ${job.failed || 0}${reasons ? `（${reasons}）` : ''}`)
      } else {
        ElMessage.success(`封面抓取结束：成功 ${job.success || 0}，跳过 ${job.skip || 0}`)
      }
    }
  }, 1500)
}

async function upload(file) {
  if (!(file.type || '').startsWith('image/')) {
    ElMessage.warning('只能上传图片文件')
    return false
  }
  const form = new FormData()
  form.append('file', file)
  try {
    const data = await fileApi.upload(form)
    Object.assign(uploaded, data)
    ElMessage.success('上传成功')
    load()
  } catch {
    /* 拦截器已提示 */
  }
  return false
}

onMounted(load)
onBeforeUnmount(() => clearInterval(timer))
</script>

<style scoped>
.row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
  align-items: start;
}
.sub {
  margin: 0 0 10px;
  font-size: 14px;
  border-left: 3px solid var(--bs-primary);
  padding-left: 8px;
}
.sub-title {
  font-size: 13px;
  color: var(--bs-text-sub);
}
.logs {
  margin: 10px 0 0;
  background: #1f2733;
  color: #cfe0ff;
  border-radius: 8px;
  padding: 10px;
  font-size: 12px;
  height: 150px;
  overflow: auto;
  white-space: pre-wrap;
}
.preview {
  max-width: 160px;
  border-radius: 8px;
}
.grow {
  flex: 1;
}
.bs-title .grow {
  flex: 1;
}
</style>
