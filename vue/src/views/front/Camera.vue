<template>
  <div class="bs-page">
    <section class="bs-card">
      <div class="bs-title">
        <el-icon><Camera /></el-icon>拍照搜书
        <small>上传图书照片 → 视觉模型识别书名 / 作者 → 转文本 query → 语义检索与推荐</small>
      </div>

      <div class="cols">
        <div class="left">
          <el-upload class="uploader" drag :auto-upload="false" :show-file-list="false" accept="image/*"
                     :on-change="onFile">
            <img v-if="preview" :src="preview" class="shot" alt="预览" />
            <template v-else>
              <el-icon size="42" color="#9aa6b8"><PictureFilled /></el-icon>
              <div class="el-upload__text">把封面照片拖到这里，或<em>点击选择</em></div>
            </template>
          </el-upload>
          <!-- 修复 DEF-033：uploading 已绑到 UI 上，上传不再“静悄悄” -->
          <div v-if="uploading" class="bs-sub mt10"><el-icon class="is-loading"><Loading /></el-icon> 正在上传图片…</div>
          <div v-else-if="image" class="bs-sub mt10">已就绪：{{ image.split('/').pop() }}</div>
          <div class="bs-sub mt10">支持 jpg / png / webp，单张不超过 {{ maxMb }}MB；未配置视觉模型时用 Pillow 分析尺寸与主色生成弱标签。</div>

          <el-input v-model="question" class="mt10" placeholder="补充一句需求（可选）：想找同系列 / 更浅读的版本" />
          <div class="bs-flex mt10">
            <el-button type="primary" :loading="searching" :disabled="!image || uploading" @click="search">
              <el-icon><Search /></el-icon>&nbsp;识别并找书
            </el-button>
            <el-button :loading="recognizing" :disabled="!image || uploading" @click="recognize">仅识别封面</el-button>
            <el-button v-if="searching" text type="danger" @click="cancelSearch">取消</el-button>
            <el-button text @click="reset">清空</el-button>
            <span v-if="searching || recognizing" class="bs-sub">已耗时 {{ elapsed }}s（多节点推理通常 10~130s）</span>
          </div>
        </div>

        <div class="right">
          <div v-if="recognized.engine || recognized.title" class="bs-card inner">
            <div class="bs-title">
              <el-icon><View /></el-icon>识别结果
              <el-tag size="small" :type="recognized.engine === 'vision' ? 'success' : 'warning'">
                {{ recognized.engine === 'vision' ? '视觉大模型' : '本地图像分析' }}
              </el-tag>
              <el-tag v-if="recognized.confidence" size="small" effect="plain">
                置信度 {{ Math.round((recognized.confidence || 0) * 100) }}%
              </el-tag>
            </div>
            <el-descriptions :column="1" size="small" border>
              <el-descriptions-item label="书名">{{ recognized.title || '未识别到明确书名' }}</el-descriptions-item>
              <el-descriptions-item label="作者">{{ recognized.author || '—' }}</el-descriptions-item>
              <el-descriptions-item label="出版社">{{ recognized.publisher || '—' }}</el-descriptions-item>
              <el-descriptions-item label="推断分类">{{ recognized.category || '—' }}</el-descriptions-item>
              <el-descriptions-item label="弱标签">{{ (recognized.keywords || []).join(' / ') || '—' }}</el-descriptions-item>
              <el-descriptions-item label="检索语句">{{ recognized.query || '—' }}</el-descriptions-item>
            </el-descriptions>
            <div v-if="recognized.desc" class="bs-sub mt10">{{ recognized.desc }}</div>
            <div v-if="hint" class="hint">{{ hint }}</div>
          </div>

          <div v-else-if="!searched" class="placeholder">
            <el-icon size="40" color="#c2cbd9"><PictureFilled /></el-icon>
            <p>还没有图片。上传一张封面，或直接试试<router-link to="/front/assistant"> AI 助手</router-link>。</p>
          </div>

          <div v-if="matched.length" class="bs-card inner mt14">
            <div class="bs-title"><el-icon><Link /></el-icon>书库命中</div>
            <div v-for="m in matched" :key="m.id" class="hit" @click="open(m.id)">
              <img :src="m.cover" :alt="m.title" />
              <div>
                <b>{{ m.title }}</b>
                <div class="bs-sub">{{ m.author }}</div>
              </div>
              <el-button link type="primary" size="small">详情</el-button>
            </div>
          </div>

          <div v-if="answer" class="bs-card inner mt14">
            <div class="trace-step mb10">
              <el-tag size="small" type="primary" effect="dark">{{ INTENT_TEXT[intent] || intent }}</el-tag>
              <el-tag size="small" :type="engine === 'llm' ? 'success' : 'warning'" effect="plain">
                {{ engine === 'llm' ? '大模型' : '本地规则' }}
              </el-tag>
              <span>耗时 {{ fmtMs(costMs) }}</span>
              <TraceSteps :trace="trace" />
            </div>
            <MarkdownView :content="answer" />
            <div v-if="recs.length" class="book-grid mt14">
              <BookCard v-for="b in recs" :key="b.bookId" :book="b" @open="open(b.bookId)" />
            </div>
          </div>
        </div>
      </div>
    </section>

    <BookDrawer v-model="drawer.visible" :book-id="drawer.bookId" />
  </div>
</template>

<script setup>
import { computed, onUnmounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Camera, PictureFilled, Search, View, Link, Loading } from '@element-plus/icons-vue'
import BookCard from '@/components/BookCard.vue'
import BookDrawer from '@/components/BookDrawer.vue'
import MarkdownView from '@/components/MarkdownView.vue'
import TraceSteps from '@/components/TraceSteps.vue'
import { visionApi } from '@/api'
import { INTENT_TEXT, fmtMs } from '@/utils/format'
import { usePending } from '@/utils/pending'
import { fullUrl } from '@/utils/request'

const maxMb = 8
const preview = ref('')
const image = ref('')
const question = ref('')
const uploading = ref(false)
const searched = ref(false)
const hint = ref('')
const recognized = reactive({})
const matched = ref([])
const recs = ref([])
const answer = ref('')
const trace = ref([])
const intent = ref('')
const engine = ref('')
const costMs = ref(0)
const drawer = reactive({ visible: false, bookId: 0 })
// 修复 DEF-032/DEF-033：两条长链路各自有耗时与取消状态
const searchTask = usePending()
const recognizeTask = usePending()
const searching = searchTask.busy
const recognizing = recognizeTask.busy
const elapsed = computed(() => Math.max(searchTask.elapsed.value, recognizeTask.elapsed.value))

function revokePreview() {
  // 修复 DEF-033：createObjectURL 从未释放，连续选图会泄漏 Blob
  if (preview.value) URL.revokeObjectURL(preview.value)
  preview.value = ''
}

onUnmounted(revokePreview)

async function onFile(file) {
  const raw = file.raw || file
  if (!raw) return
  if (!(raw.type || '').startsWith('image/')) return ElMessage.warning('只能上传图片文件')
  if (raw.size > maxMb * 1024 * 1024) return ElMessage.warning(`图片超过 ${maxMb}MB`)
  revokePreview()
  preview.value = URL.createObjectURL(raw)
  uploading.value = true
  try {
    const form = new FormData()
    form.append('file', raw)
    const data = await visionApi.upload(form)
    image.value = data.path
    Object.assign(recognized, {})
    ElMessage.success('上传成功，可开始识别')
  } catch {
    /* 拦截器已提示 */
  } finally {
    uploading.value = false
  }
}

function reset() {
  revokePreview()
  image.value = ''
  question.value = ''
  hint.value = ''
  searched.value = false
  answer.value = ''
  recs.value = []
  matched.value = []
  trace.value = []
  Object.assign(recognized, { title: '', author: '', engine: '' })
}

async function recognize() {
  const config = recognizeTask.start()
  try {
    const data = await visionApi.recognize(image.value, config)
    Object.assign(recognized, data.recognized || {})
    hint.value = data.hint || ''
    searched.value = true
  } catch {
    /* 取消或拦截器已提示 */
  } finally {
    recognizeTask.stop()
  }
}

function cancelSearch() {
  searchTask.abort()
  ElMessage.info('已取消本次识别请求')
}

async function search() {
  const config = searchTask.start()
  try {
    const form = new FormData()
    form.append('image', image.value)
    form.append('question', question.value || '')
    form.append('sessionId', 'camera')
    const data = await visionApi.search(form, config)
    Object.assign(recognized, data.recognized || {})
    matched.value = data.matched || []
    recs.value = (data.recommendations || []).map((b) => ({ ...b, cover: fullUrl(b.cover) }))
    answer.value = data.answer
    trace.value = data.trace || []
    intent.value = data.intent
    engine.value = data.engine
    costMs.value = data.costMs
    searched.value = true
  } catch {
    /* 取消或拦截器已提示 */
  } finally {
    searchTask.stop()
  }
}

const open = (id) => {
  drawer.bookId = id
  drawer.visible = true
}
</script>

<style scoped>
.cols {
  display: grid;
  grid-template-columns: 330px 1fr;
  gap: 16px;
  align-items: start;
}
.uploader :deep(.el-upload-dragger) {
  padding: 22px 12px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
}
.shot {
  max-width: 100%;
  max-height: 320px;
  border-radius: 8px;
  object-fit: contain;
}
.inner {
  box-shadow: none;
  border: 1px solid var(--bs-border);
  padding: 12px;
}
.placeholder {
  border: 1px dashed var(--bs-border);
  border-radius: 10px;
  padding: 46px 20px;
  text-align: center;
  color: var(--bs-text-sub);
}
.hit {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 0;
  cursor: pointer;
  border-bottom: 1px dashed var(--bs-border);
}
.hit img {
  width: 36px;
  aspect-ratio: 3 / 4;
  object-fit: cover;
  border-radius: 4px;
}
.hint {
  margin-top: 8px;
  font-size: 12px;
  color: #8a6100;
  background: #fff7e6;
  border-radius: 6px;
  padding: 6px 8px;
}
</style>
