<template>
  <div class="bs-page">
    <section class="bs-card">
      <div class="bs-title">
        <el-icon><Notebook /></el-icon>图书管理
        <small>共 {{ total }} 本 · 向量库 {{ vector.docs || 0 }} docs / {{ vector.dim || 0 }} 维（{{ vector.engine || '—' }}）</small>
      </div>

      <div class="bs-toolbar">
        <el-input v-model="query.keyword" placeholder="书名 / 作者" clearable style="width: 200px" @keyup.enter="reload" />
        <el-select v-model="query.category" placeholder="全部分类" clearable style="width: 150px" @change="reload">
          <el-option v-for="c in categories" :key="c.name" :label="`${c.name}（${c.count}）`" :value="c.name" />
        </el-select>
        <el-select v-model="query.sortBy" style="width: 120px" @change="reload">
          <el-option label="按评分" value="rating" />
          <el-option label="按热度" value="heat" />
          <el-option label="按最新" value="new" />
        </el-select>
        <el-button type="primary" plain @click="reload"><el-icon><Search /></el-icon>&nbsp;查询</el-button>
        <span class="grow"></span>
        <el-button type="success" @click="openForm()"><el-icon><Plus /></el-icon>&nbsp;新增图书</el-button>
        <el-button :loading="reindexing" @click="reindex">
          <el-icon><Refresh /></el-icon>&nbsp;重建向量索引
        </el-button>
        <el-button :loading="cover.running" @click="fetchAll">
          <el-icon><Picture /></el-icon>&nbsp;批量抓取封面
        </el-button>
      </div>

      <el-alert v-if="cover.running || cover.done" :closable="false" class="mb10"
                :type="cover.failed ? 'warning' : 'success'" show-icon>
        <div class="bs-flex" style="justify-content: space-between">
          <span>封面抓取：{{ cover.done }}/{{ cover.total }} 完成，成功 {{ cover.success }}，失败 {{ cover.failed }}，跳过 {{ cover.skip || 0 }}</span>
          <el-button v-if="cover.running" link size="small" @click="stopPoll">后台运行中…</el-button>
        </div>
        <el-progress :percentage="coverPct" :indeterminate="cover.running && !cover.total" :stroke-width="8" />
        <div v-if="cover.current" class="bs-sub">当前：{{ cover.current }}</div>
        <div v-if="cover.reasons" class="bs-sub">失败原因：{{ cover.reasons }}</div>
      </el-alert>

      <el-alert v-if="error" :title="error" type="error" show-icon closable class="mb10" @close="error = ''" />

      <el-table :data="list" v-loading="loading" size="small" border stripe>
        <el-table-column width="62">
          <template #default="{ row }">
            <img class="thumb pointer" :src="row.cover" :alt="row.title" @click="openDetail(row.id)" />
          </template>
        </el-table-column>
        <el-table-column prop="title" label="书名" min-width="170" show-overflow-tooltip />
        <el-table-column prop="author" label="作者" width="120" show-overflow-tooltip />
        <el-table-column prop="category" label="分类" width="96" />
        <el-table-column label="标签" min-width="150">
          <template #default="{ row }">
            <el-tag v-for="t in (row.tagList || []).slice(0, 3)" :key="t" size="small" effect="plain" class="tag">{{ t }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="pages" label="页数" width="66" />
        <el-table-column label="评分" width="82">
          <template #default="{ row }">
            <span class="rate">{{ Number(row.rating || 0).toFixed(1) }}</span>
            <span class="bs-sub">/{{ row.ratingCount || 0 }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="heat" label="热度" width="70" />
        <el-table-column label="难度" width="72">
          <template #default="{ row }">{{ row.difficulty }}/5</template>
        </el-table-column>
        <el-table-column label="封面源" width="82">
          <template #default="{ row }">
            <el-tag size="small" :type="COVER_TAG[row.coverSource] || 'info'" effect="light">
              {{ row.coverSource || 'local' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="72">
          <template #default="{ row }">
            <el-tag size="small" :type="row.status === 1 ? 'success' : 'danger'">{{ row.status === 1 ? '上架' : '下架' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="184" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openForm(row)">编辑</el-button>
            <el-button link size="small" :loading="cover.one === row.id" @click="fetchOne(row)">抓封面</el-button>
            <el-button link type="danger" size="small" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <el-pagination class="mt14" background layout="prev, pager, next, sizes, total" :total="total"
                     v-model:current-page="query.pageNum" v-model:page-size="query.pageSize"
                     :page-sizes="[10, 20, 50]" @change="load" />
    </section>

    <el-dialog v-model="form.visible" :title="form.id ? '编辑图书' : '新增图书'" width="620px">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="86px">
        <div class="grid2">
          <el-form-item label="书名" prop="title">
            <el-input v-model="form.title" maxlength="120" placeholder="必填，120 字以内" />
          </el-form-item>
          <el-form-item label="作者" prop="author">
            <el-input v-model="form.author" maxlength="60" placeholder="必填" />
          </el-form-item>
          <el-form-item label="出版社" prop="publisher">
            <el-input v-model="form.publisher" maxlength="60" />
          </el-form-item>
          <el-form-item label="分类" prop="category">
            <el-select v-model="form.category" filterable allow-create default-first-option style="width: 100%">
              <el-option v-for="c in categories" :key="c.name" :label="c.name" :value="c.name" />
            </el-select>
          </el-form-item>
          <el-form-item label="ISBN" prop="isbn">
            <el-input v-model="form.isbn" maxlength="32" placeholder="用于 OpenLibrary 封面检索" />
          </el-form-item>
          <el-form-item label="标签" prop="tags">
            <el-input v-model="form.tags" maxlength="120" placeholder="逗号分隔，如：入门,实战" />
          </el-form-item>
          <el-form-item label="页数" prop="pages"><el-input-number v-model="form.pages" :min="1" :max="20000" /></el-form-item>
          <el-form-item label="定价" prop="price">
            <el-input-number v-model="form.price" :min="0" :max="99999" :precision="2" :step="5" />
          </el-form-item>
          <el-form-item label="评分" prop="rating">
            <el-input-number v-model="form.rating" :min="0" :max="5" :step="0.1" :precision="1" />
            <span class="bs-sub">0~5；读者打分后会按书架均分重算</span>
          </el-form-item>
          <el-form-item label="难度" prop="difficulty">
            <el-slider v-model="form.difficulty" :min="1" :max="5" show-stops :marks="{ 1: '入门', 3: '进阶', 5: '硬核' }" />
          </el-form-item>
        </div>
        <el-form-item label="简介" prop="description">
          <el-input v-model="form.description" type="textarea" :rows="3" maxlength="500" show-word-limit />
        </el-form-item>
        <el-form-item label="状态" prop="status">
          <el-radio-group v-model="form.status">
            <el-radio :value="1">上架</el-radio>
            <el-radio :value="0">下架</el-radio>
          </el-radio-group>
          <span class="bs-sub">保存后会自动写入本地向量库索引</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="form.visible = false">取消</el-button>
        <el-button type="primary" :loading="form.saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <BookDrawer v-model="drawer.visible" :book-id="drawer.bookId" />
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Notebook, Search, Plus, Refresh, Picture } from '@element-plus/icons-vue'
import BookDrawer from '@/components/BookDrawer.vue'
import { bookApi } from '@/api'
import { numberRule, textRule } from '@/utils/rules'

const COVER_TAG = { net: 'success', douban: 'success', openlibrary: 'success', google: 'success', generated: 'warning', local: 'info' }

const loading = ref(false)
const error = ref('')
const reindexing = ref(false)
const list = ref([])
const total = ref(0)
const categories = ref([])
const vector = ref({})
const formRef = ref(null)
const query = reactive({ keyword: '', category: '', sortBy: 'rating', pageNum: 1, pageSize: 10 })
const cover = reactive({ running: false, done: 0, total: 0, success: 0, failed: 0, skip: 0, current: '', reasons: '', one: 0 })
const form = reactive({
  visible: false, saving: false, id: 0, title: '', author: '', publisher: '', category: '',
  isbn: '', tags: '', pages: 240, price: 0, rating: 4.2, difficulty: 3, description: '', status: 1
})
// 修复 DEF-017：区间与后端 _clean_book 保持一致，不再靠后端 toast 兜底
const rules = {
  title: [textRule('书名', { max: 120 })],
  author: [textRule('作者', { max: 60 })],
  publisher: [textRule('出版社', { max: 60, required: false })],
  category: [{ required: true, message: '请选择或输入分类', trigger: 'change' }],
  isbn: [textRule('ISBN', { max: 32, required: false })],
  tags: [textRule('标签', { max: 120, required: false })],
  pages: [numberRule('页数', { min: 1, max: 20000, integer: true })],
  price: [numberRule('定价', { min: 0, max: 100000 })],
  rating: [numberRule('评分', { min: 0, max: 5 })],
  difficulty: [numberRule('难度', { min: 1, max: 5, integer: true })],
  description: [textRule('简介', { max: 500, required: false })],
  status: [numberRule('状态', { min: 0, max: 1, integer: true })]
}
const drawer = reactive({ visible: false, bookId: 0 })
let timer = null

const coverPct = computed(() => (cover.total ? Math.round((cover.done / cover.total) * 100) : 0))

async function load() {
  loading.value = true
  try {
    const data = await bookApi.page(query)
    list.value = data.list || []
    total.value = data.total || 0
    error.value = ''
  } catch {
    // 修复 DEF-016：不再抛 unhandled rejection，同时给出可重试的空态
    list.value = []
    total.value = 0
    error.value = '图书列表加载失败，请检查权限或后端状态'
  } finally {
    loading.value = false
  }
}

function reload() {
  query.pageNum = 1
  load()
}

async function loadMeta() {
  // 修复 DEF-021：两个无依赖接口并行
  const [cats, vec] = await Promise.all([
    bookApi.categories().catch(() => []), bookApi.vectorStats().catch(() => ({}))
  ])
  categories.value = cats || []
  vector.value = vec || {}
}

function openForm(row) {
  Object.assign(form, {
    visible: true, saving: false, id: row?.id || 0, title: row?.title || '', author: row?.author || '',
    publisher: row?.publisher || '', category: row?.category || '', isbn: row?.isbn || '', tags: row?.tags || '',
    pages: row?.pages || 240, price: row?.price || 0, rating: row?.rating ?? 4.2,
    difficulty: row?.difficulty || 3, description: row?.description || '', status: row?.status ?? 1
  })
  formRef.value?.clearValidate()
}

async function save() {
  try {
    await formRef.value.validate()
  } catch {
    return ElMessage.warning('请先修正表单中标红项')
  }
  form.saving = true
  try {
    const body = { ...form }
    delete body.visible
    delete body.saving
    if (form.id) await bookApi.update(body)
    else await bookApi.add(body)
    ElMessage.success(form.id ? '已更新' : '已新增')
    form.visible = false
    load()
    loadMeta()
  } catch {
    /* 拦截器已提示 */
  } finally {
    form.saving = false
  }
}

async function remove(row) {
  const pass = await ElMessageBox.confirm(
    `删除《${row.title}》？同时会清理相关书架记录与向量索引。`, '危险操作', { type: 'warning' }
  ).then(() => true).catch(() => false)
  if (!pass) return
  try {
    await bookApi.remove(row.id)
    ElMessage.success('已删除')
    load()
    loadMeta()
  } catch {
    /* 拦截器已提示 */
  }
}

async function reindex() {
  reindexing.value = true
  try {
    const stats = await bookApi.reindex()
    vector.value = stats
    ElMessage.success(`索引重建完成：${stats.indexed}/${stats.total} 本，维度 ${stats.dim}`)
  } catch {
    /* 拦截器已提示 */
  } finally {
    reindexing.value = false
  }
}

async function fetchOne(row) {
  cover.one = row.id
  try {
    const data = await bookApi.fetchCover(row.id)
    row.cover = data.cover
    row.coverSource = data.source
    // 修复 DEF-034：降级时把后端透传的原因一并说出，不再只说“未命中”
    if (data.source === 'generated') {
      ElMessage.warning(`联网未找到封面${data.reason ? `（${data.reason}）` : ''}，已生成本地封面`)
    } else {
      ElMessage.success('真实封面已更新')
    }
    loadMeta()
  } catch {
    /* 拦截器已提示 */
  } finally {
    cover.one = 0
  }
}

async function fetchAll() {
  try {
    await bookApi.fetchAllCover(50, 0)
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
    Object.assign(cover, {
      running: !!job.running, total: job.total || 0, done: job.done || 0,
      success: job.success || 0, failed: job.failed || 0, skip: job.skip || 0, current: job.current || '',
      reasons: Object.keys(job.errors || {}).slice(0, 3).join(' / ')
    })
    if (!job.running) {
      clearInterval(timer)
      if (job.failed) {
        ElMessage.warning(`封面抓取结束：成功 ${job.success || 0}，失败 ${job.failed || 0}，详见「文件与索引」页`)
      } else {
        ElMessage.success(`封面抓取结束：成功 ${job.success || 0}，跳过 ${job.skip || 0}`)
      }
      load()
      loadMeta()
    }
  }, 1500)
}

function stopPoll() {
  clearInterval(timer)
}

const openDetail = (id) => {
  drawer.bookId = id
  drawer.visible = true
}

onMounted(() => {
  load()
  loadMeta()
})
onBeforeUnmount(stopPoll)
</script>

<style scoped>
.thumb {
  width: 40px;
  aspect-ratio: 3 / 4;
  object-fit: cover;
  border-radius: 3px;
  background: #eef1f7;
}
.tag {
  margin-right: 4px;
}
.rate {
  color: var(--bs-accent);
  font-weight: 600;
}
.grid2 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 12px;
}
.grow {
  flex: 1;
}
.bs-title .grow {
  flex: 1;
}
</style>
