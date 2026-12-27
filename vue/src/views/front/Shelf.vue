<template>
  <div class="bs-page">
    <section class="bs-card">
      <div class="bs-title">
        <el-icon><Collection /></el-icon>我的书架
        <small>想读 / 在读 / 已读三态 + 评分 + 进度 + 短评，书架行为会进入画像并影响推荐</small>
        <span class="grow"></span>
        <el-button type="primary" plain size="small" @click="router.push('/front/hall')">
          <el-icon><Plus /></el-icon>&nbsp;去书城添加
        </el-button>
      </div>

      <div class="kpi-grid mb10">
        <div class="kpi"><div class="num">{{ counts.want }}</div><div class="label">想读</div></div>
        <div class="kpi"><div class="num">{{ counts.reading }}</div><div class="label">在读</div></div>
        <div class="kpi"><div class="num">{{ counts.read }}</div><div class="label">已读</div></div>
        <!-- 修复 DEF-022：均分 / 平均进度改用后端全量 summary，不再按当前页估算 -->
        <div class="kpi">
          <div class="num">{{ summary.avgRating || '—' }}</div>
          <div class="label">我的均分<small v-if="summary.ratedCount">（{{ summary.ratedCount }} 本已评）</small></div>
        </div>
        <div class="kpi"><div class="num">{{ summary.avgProgress }}%</div><div class="label">平均进度</div></div>
      </div>

      <div class="bs-toolbar">
        <el-radio-group v-model="query.status" @change="reload">
          <el-radio-button value="">全部</el-radio-button>
          <el-radio-button value="want">想读</el-radio-button>
          <el-radio-button value="reading">在读</el-radio-button>
          <el-radio-button value="read">已读</el-radio-button>
        </el-radio-group>
        <el-input v-model="query.keyword" placeholder="书名 / 作者" clearable style="width: 200px" @keyup.enter="reload" />
        <el-button plain @click="reload"><el-icon><Search /></el-icon>&nbsp;查询</el-button>
        <span class="grow"></span>
        <el-button type="success" plain @click="makePlan">用书架的书生成阅读计划</el-button>
      </div>

      <div v-loading="loading">
        <div v-if="list.length" class="rows">
          <div v-for="row in list" :key="row.shelfId" class="row">
            <img :src="row.cover" :alt="row.title" @click="open(row.bookId)" />
            <div class="info">
              <div class="bs-flex">
                <b class="pointer" @click="open(row.bookId)">{{ row.title }}</b>
                <el-tag size="small" :type="SHELF_TAG[row.status]">{{ row.statusText }}</el-tag>
              </div>
              <div class="bs-sub">{{ row.author }} · {{ row.category }} · {{ row.pages }} 页 · {{ row.updateTime || '' }}</div>
              <el-input v-model="row.comment" size="small" class="mt10" maxlength="120" show-word-limit
                        placeholder="写一句短评（不含链接与标签）" @blur="autosave(row, 'comment')" />
              <div class="bs-flex mt10">
                <el-rate v-model="row.rating" size="small" allow-half show-score score-template="{value}"
                         :disabled="saving" @change="autosave(row, 'rating')" />
                <el-slider v-model="row.progress" :max="100" :step="5" size="small" class="grow"
                           :disabled="saving" @change="autosave(row, 'progress')" />
                <span class="bs-sub">{{ row.progress || 0 }}%</span>
              </div>
            </div>
            <div class="ops">
              <el-select v-model="row.status" size="small" style="width: 92px" @change="autosave(row, 'status')">
                <el-option label="想读" value="want" />
                <el-option label="在读" value="reading" />
                <el-option label="已读" value="read" />
              </el-select>
              <el-button size="small" text type="danger" @click="remove(row)">移出书架</el-button>
            </div>
          </div>
        </div>
        <el-empty v-else description="书架还是空的，去图书大厅挑几本吧">
          <el-button type="primary" @click="router.push('/front/hall')">逛图书大厅</el-button>
        </el-empty>
      </div>

      <el-pagination v-if="total > query.pageSize" class="mt14" background layout="prev, pager, next, total"
                     :total="total" v-model:current-page="query.pageNum" :page-size="query.pageSize" @change="load" />
    </section>

    <section v-if="advice.length" class="bs-card mt14">
      <div class="bs-title">
        <el-icon><Opportunity /></el-icon>依据书架的个性化推荐
        <small>{{ adviceQuery }}</small>
      </div>
      <div class="book-grid">
        <BookCard v-for="b in advice" :key="b.bookId" :book="b" @open="open(b.bookId)" />
      </div>
    </section>

    <BookDrawer v-model="drawer.visible" :book-id="drawer.bookId" @saved="load" />
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Collection, Plus, Search, Opportunity } from '@element-plus/icons-vue'
import BookCard from '@/components/BookCard.vue'
import BookDrawer from '@/components/BookDrawer.vue'
import { recommendApi, shelfApi } from '@/api'
import { SHELF_TAG } from '@/utils/format'

const router = useRouter()
const loading = ref(false)
const saving = ref(false)
const list = ref([])
const total = ref(0)
const counts = reactive({ want: 0, reading: 0, read: 0 })
const summary = reactive({ total: 0, avgRating: 0, avgProgress: 0, ratedCount: 0 })
const advice = ref([])
const adviceQuery = ref('')
const drawer = reactive({ visible: false, bookId: 0 })
const query = reactive({ status: '', keyword: '', pageNum: 1, pageSize: 10 })

async function load() {
  loading.value = true
  try {
    const data = await shelfApi.list(query)
    list.value = data.page?.list || []
    total.value = data.page?.total || 0
    Object.assign(counts, data.counts || {})
    Object.assign(summary, data.summary || {})
  } catch {
    /* 修复 DEF-016：拦截器已提示，这里只需保证 loading 复位 */
    list.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function reload() {
  query.pageNum = 1
  load()
}

/** 修复 DEF-017：本地先做区间校验，避免把越界值打到后端再等报错 */
const RULES = {
  rating: (v) => (v >= 0 && v <= 5 ? '' : '评分需在 0~5 之间'),
  progress: (v) => (v >= 0 && v <= 100 ? '' : '进度需在 0~100 之间'),
  comment: (v) => (!v || String(v).length <= 120 ? '' : '短评不能超过 120 字'),
  status: (v) => (['want', 'reading', 'read'].includes(v) ? '' : '书架状态不合法')
}

async function autosave(row, field) {
  const error = RULES[field]?.(row[field])
  if (error) {
    ElMessage.warning(error)
    return load()
  }
  const body = { bookId: row.bookId, status: row.status }
  if (field !== 'status') body[field] = row[field]
  saving.value = true
  try {
    await shelfApi.save(body)
    if (field === 'rating' || field === 'status' || field === 'progress') load()
    else ElMessage.success('短评已保存')
  } catch {
    load()
  } finally {
    saving.value = false
  }
}

async function remove(row) {
  try {
    await ElMessageBox.confirm(`把《${row.title}》移出书架？`, '提示', { type: 'warning' })
  } catch {
    return // 修复 DEF-016：取消不是异常
  }
  try {
    await shelfApi.remove(row.shelfId)
    ElMessage.success('已移出书架')
    load()
  } catch {
    /* 拦截器已提示 */
  }
}

async function loadAdvice() {
  const data = await recommendApi.personal(6).catch(() => null)
  advice.value = data?.list || []
  adviceQuery.value = data?.query || ''
}

function makePlan() {
  const ids = list.value.filter((r) => r.status !== 'read').slice(0, 3).map((r) => r.bookId)
  if (!ids.length) return ElMessage.warning('先标记几本「想读 / 在读」的书')
  router.push({ path: '/front/plans', query: { bookIds: ids.join(','), goal: '两周读完书架上正在看的书' } })
}

const open = (id) => {
  drawer.bookId = id
  drawer.visible = true
}

onMounted(() => {
  load()
  loadAdvice()
})
</script>

<style scoped>
.rows {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.row {
  display: flex;
  gap: 12px;
  border: 1px solid var(--bs-border);
  border-radius: 10px;
  padding: 10px;
}
.row img {
  width: 84px;
  aspect-ratio: 3 / 4;
  object-fit: cover;
  border-radius: 6px;
  cursor: pointer;
  background: #eef1f7;
}
.info {
  flex: 1;
  min-width: 0;
}
.ops {
  display: flex;
  flex-direction: column;
  gap: 8px;
  justify-content: center;
}
.grow {
  flex: 1;
}
.bs-title .grow {
  flex: 1;
}
</style>
