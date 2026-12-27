<template>
  <div class="bs-page">
    <!-- 智能检索：自然语言 → RAG 语义检索 -->
    <section class="bs-card hero">
      <div class="bs-title">
        <el-icon><Search /></el-icon>智能检索
        <small>自然语言提问 → 语义召回 + 协同过滤 + 画像加权，返回带推荐理由的书单</small>
      </div>
      <div class="bs-toolbar" style="margin-bottom: 0">
        <el-input v-model="ask.query" size="large" class="grow" clearable
                  placeholder="例如：推荐几本入门机器学习、讲的通俗一点的书" @keyup.enter="smartSearch">
          <template #prefix><el-icon><MagicStick /></el-icon></template>
        </el-input>
        <el-button size="large" type="primary" :loading="ask.loading" @click="smartSearch">语义检索</el-button>
        <el-button size="large" :disabled="ask.loading" @click="toAssistant">和助手聊</el-button>
        <el-button v-if="ask.loading" size="large" text type="danger" @click="cancelSearch">取消</el-button>
      </div>
      <div class="chips">
        <span class="bs-sub">试试：</span>
        <el-tag v-for="s in samples" :key="s" size="small" effect="plain" class="pointer" @click="ask.query = s; smartSearch()">
          {{ s }}
        </el-tag>
      </div>

      <div v-if="ask.result" class="result">
        <div class="trace-step mb10">
          <el-tag size="small" type="primary" effect="dark">{{ INTENT_TEXT[ask.result.intent] || ask.result.intent }}</el-tag>
          <el-tag size="small" :type="ask.result.engine === 'llm' ? 'success' : 'warning'" effect="plain">
            {{ ask.result.engine === 'llm' ? '大模型重排' : '本地四路混合打分' }}
          </el-tag>
          <span>耗时 {{ fmtMs(ask.result.costMs) }}</span>
          <span v-if="ask.elapsed" class="bs-sub">已耗时 {{ ask.elapsed }}s</span>
          <TraceSteps :trace="ask.result.trace" />
        </div>
        <MarkdownView :content="ask.result.answer" />
        <div v-if="ask.result.recommendations?.length" class="book-grid mt14">
          <BookCard v-for="b in ask.result.recommendations" :key="b.bookId" :book="b" @open="open(b.bookId)" />
        </div>
      </div>
    </section>

    <!-- 图书大厅 -->
    <section class="bs-card mt14">
      <div class="bs-title">
        <el-icon><Reading /></el-icon>图书大厅
        <small>共 {{ total }} 本</small>
        <span class="grow"></span>
        <el-button v-if="isReader()" link type="primary" @click="loadPersonal">看看为我推荐的</el-button>
      </div>

      <div class="bs-toolbar">
        <el-input v-model="query.keyword" placeholder="书名 / 作者" clearable style="width: 220px"
                  @keyup.enter="reload(1)" @clear="reload(1)" />
        <el-select v-model="query.category" placeholder="全部分类" clearable style="width: 160px" @change="reload(1)">
          <el-option v-for="c in categories" :key="c.name" :label="`${c.name}（${c.count}）`" :value="c.name" />
        </el-select>
        <el-radio-group v-model="query.sortBy" @change="reload(1)">
          <el-radio-button value="rating">评分</el-radio-button>
          <el-radio-button value="heat">热度</el-radio-button>
          <el-radio-button value="new">最新</el-radio-button>
        </el-radio-group>
        <el-button type="primary" plain @click="reload(1)">
          <el-icon><Filter /></el-icon>&nbsp;筛选
        </el-button>
      </div>

      <div v-if="personal.length" class="personal">
        <div class="bs-flex mb10">
          <el-icon color="#f0a020"><Star /></el-icon><b>个性化推荐</b>
          <span class="bs-sub">依据：{{ personalQuery || '书架偏好' }}</span>
          <el-button link @click="personal = []">关闭</el-button>
        </div>
        <div class="book-grid">
          <BookCard v-for="b in personal" :key="b.bookId" :book="b" @open="open(b.bookId)" />
        </div>
      </div>

      <div v-loading="loading" class="mt14">
        <div v-if="list.length" class="book-grid">
          <BookCard v-for="b in list" :key="b.id" :book="b" @open="open(b.id)">
            <template #footer="{ book }">
              <div class="bs-flex" style="justify-content: space-between; margin-top: 6px">
                <el-button link type="primary" size="small" @click.stop="quickShelf(book, 'want')">想读</el-button>
                <el-button link type="primary" size="small" @click.stop="quickShelf(book, 'reading')">在读</el-button>
                <el-button link type="primary" size="small" @click.stop="quickShelf(book, 'read')">已读</el-button>
              </div>
            </template>
          </BookCard>
        </div>
        <el-empty v-else description="没有匹配的图书" />
      </div>

      <el-pagination class="mt14" background layout="prev, pager, next, sizes, total" :total="total"
                     v-model:current-page="query.pageNum" v-model:page-size="query.pageSize"
                     :page-sizes="[12, 24, 48]" @change="loadBooks" />
    </section>

    <BookDrawer v-model="drawer.visible" :book-id="drawer.bookId" @saved="loadBooks" />
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Search, MagicStick, Reading, Filter, Star } from '@element-plus/icons-vue'
import BookCard from '@/components/BookCard.vue'
import BookDrawer from '@/components/BookDrawer.vue'
import MarkdownView from '@/components/MarkdownView.vue'
import TraceSteps from '@/components/TraceSteps.vue'
import { bookApi, recommendApi, shelfApi } from '@/api'
import { isReader } from '@/utils/auth'
import { INTENT_TEXT, fmtMs } from '@/utils/format'
import { usePending } from '@/utils/pending'

const router = useRouter()
const loading = ref(false)
const list = ref([])
const total = ref(0)
const categories = ref([])
const personal = ref([])
const personalQuery = ref('')
const query = reactive({ keyword: '', category: '', sortBy: 'rating', pageNum: 1, pageSize: 12 })
const ask = reactive({ query: '', loading: false, result: null, elapsed: 0 })
const askTask = usePending()
const drawer = reactive({ visible: false, bookId: 0 })

const samples = [
  '想学 Python 数据分析，从入门到能干活',
  '几本讲透分布式系统的书',
  '睡前读的散文，节奏慢一点'
]
const SHELF_SHORT = { want: '想读', reading: '在读', read: '已读' }

async function loadBooks() {
  loading.value = true
  try {
    const data = await bookApi.page(query)
    list.value = data.list || []
    total.value = data.total || 0
  } catch {
    /* 修复 DEF-016：失败时清列表而不是保留上一页脏数据，拦截器已提示 */
    list.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function reload(pageNum = 1) {
  query.pageNum = pageNum
  loadBooks()
}

function open(id) {
  drawer.bookId = id
  drawer.visible = true
}

async function smartSearch() {
  const text = ask.query.trim()
  if (!text) return ElMessage.warning('先输入一句检索需求')
  if (text.length > 300) return ElMessage.warning('检索需求不能超过 300 字')
  const config = askTask.start()
  ask.loading = true
  ask.elapsed = askTask.elapsed.value
  const tick = setInterval(() => { ask.elapsed = askTask.elapsed.value }, 1000)
  try {
    ask.result = await recommendApi.ask({ query: text, sessionId: 'hall-search' }, config)
  } catch {
    /* 取消或拦截器已提示，保留上一次结果供对照 */
  } finally {
    clearInterval(tick)
    askTask.stop()
    ask.loading = false
  }
}

function cancelSearch() {
  askTask.abort()
  ask.loading = false
  ElMessage.info('已取消本次检索')
}

async function loadPersonal() {
  if (!isReader()) return router.push('/login')
  try {
    const data = await recommendApi.personal(8)
    personal.value = data.list || []
    personalQuery.value = data.query || ''
    if (!personal.value.length) ElMessage.info('书架还没有记录，先去标记几本书吧')
  } catch {
    personal.value = []
  }
}

async function quickShelf(book, status) {
  if (!isReader()) return router.push('/login')
  try {
    await shelfApi.save({ bookId: book.id, status })
    ElMessage.success(`已加入书架 · ${SHELF_SHORT[status]}`)
  } catch {
    /* 拦截器已提示 */
  }
}

const toAssistant = () => router.push('/front/assistant')

onMounted(() => {
  // 修复 DEF-021：两个无依赖请求并行，不再等分类回来才拉图书
  bookApi.categories().then((d) => { categories.value = d || [] }).catch(() => { categories.value = [] })
  loadBooks()
})
</script>

<style scoped>
.hero {
  background: linear-gradient(135deg, #fff 60%, #eef4ff 100%);
}
.hero .grow {
  flex: 1;
}
.chips {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 10px;
}
.result {
  margin-top: 14px;
  border-top: 1px dashed var(--bs-border);
  padding-top: 12px;
}
.personal {
  background: #fffaf0;
  border: 1px solid #ffe7bd;
  border-radius: 10px;
  padding: 12px;
}
.bs-title .grow {
  flex: 1;
}
</style>
