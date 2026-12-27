<template>
  <div class="bs-page chat">
    <aside class="bs-card sessions">
      <div class="bs-flex" style="justify-content: space-between">
        <b>会话</b>
        <el-button size="small" type="primary" plain @click="newSession">
          <el-icon><Plus /></el-icon>&nbsp;新建
        </el-button>
      </div>
      <el-input v-model="filter" size="small" placeholder="筛选问题" clearable class="mt10" />
      <div class="list">
        <div v-for="s in filteredSessions" :key="s.sessionId"
             :class="['item', { active: s.sessionId === sessionId }]" @click="switchSession(s.sessionId)">
          <div class="ellipsis">{{ s.title || s.sessionId }}</div>
          <div class="bs-sub">{{ s.count }} 条 · {{ fmtTime(s.lastTime).slice(5, 16) }}</div>
        </div>
        <div v-if="!filteredSessions.length" class="bs-empty">暂无历史会话</div>
      </div>
      <el-button size="small" text type="danger" class="mt10" @click="clearAll">清空全部对话</el-button>
    </aside>

    <section class="bs-card panel">
      <div class="bs-title">
        <el-icon><ChatDotRound /></el-icon>AI 推荐助手
        <small>一次提问触发一次完整 Agent 协作（Supervisor → 专家节点 → Reviewer）</small>
        <span class="grow"></span>
        <el-tag v-if="last.engine" size="small" :type="last.engine === 'llm' ? 'success' : 'warning'" effect="plain">
          本次引擎：{{ last.engine === 'llm' ? '大模型' : '本地规则' }}
        </el-tag>
      </div>

      <div ref="scroller" class="msgs">
        <div v-if="!messages.length" class="welcome">
          <h3>在读什么，或者想读什么？</h3>
          <p class="bs-sub">可以问我推荐、让我排计划，也可以上传封面拍照搜书。</p>
          <div class="quick">
            <div v-for="q in quicks" :key="q.text" class="q" @click="send(q.text)">
              <el-icon><component :is="q.icon" /></el-icon>{{ q.text }}
            </div>
          </div>
        </div>

        <div v-for="(m, i) in messages" :key="i" :class="['msg', m.role]">
          <div class="avatar">
            <el-icon v-if="m.role === 'user'"><User /></el-icon>
            <el-icon v-else><MagicStick /></el-icon>
          </div>
          <div class="bubble">
            <MarkdownView :content="m.content" />
            <div v-if="m.image" class="img-wrap"><img :src="m.image" alt="上传图片" /></div>
            <div v-if="m.restored" class="bs-sub">↩ 历史回显（完整节点链路不入库，仅保留结果）</div>

            <div v-if="m.recommendations?.length" class="recs">
              <div v-for="b in m.recommendations" :key="b.bookId" class="rec" @click="open(b.bookId)">
                <img :src="b.cover" :alt="b.title" />
                <div class="rec-body">
                  <div class="bs-flex">
                    <b>{{ b.title }}</b>
                    <span class="bs-sub">{{ b.author }}</span>
                    <el-tag v-if="b.external" size="small" type="warning" effect="plain">联网补充</el-tag>
                  </div>
                  <div v-if="b.reason" class="reason-line">{{ b.reason }}</div>
                </div>
                <span class="score">★ {{ Number(b.rating || 0).toFixed(1) }}</span>
              </div>
            </div>

            <div v-if="m.plan?.planId" class="plan-box">
              <div class="bs-flex">
                <el-icon color="#33c7a5"><Calendar /></el-icon>
                <b>{{ m.plan.name || '阅读计划' }}</b>
                <el-tag size="small" type="success" effect="plain">{{ m.plan.days }} 天</el-tag>
                <el-tag size="small" effect="plain">{{ m.plan.dailyMinutes }} 分钟/天</el-tag>
                <el-button link type="primary" size="small" @click="goPlan(m.plan.planId)">查看</el-button>
                <el-button link size="small" @click="regen(m.plan)">重新生成</el-button>
              </div>
              <ul>
                <li v-for="(t, ti) in (m.plan.tasks || []).slice(0, 4)" :key="ti">
                  Day{{ t.dayIndex }} · {{ t.bookTitle || '未指定书' }} {{ t.pages ? t.pages + ' 页' : '' }} · {{ t.minutes || 0 }} 分钟
                </li>
                <li v-if="(m.plan.tasks || []).length > 4" class="bs-sub">…共 {{ m.plan.tasks.length }} 项任务</li>
              </ul>
            </div>

            <div v-if="m.imageInfo && Object.keys(m.imageInfo).length" class="img-info">
              <b>识图结果</b>：{{ m.imageInfo.title || '未识别到书名' }}
              <span v-if="m.imageInfo.author"> / {{ m.imageInfo.author }}</span>
              <span class="bs-sub">（{{ m.imageInfo.engine === 'vision' ? '视觉模型' : 'PIL 主色分析' }}）</span>
            </div>

            <div v-if="m.trace?.length" class="trace-step mt10">
              <span>{{ INTENT_TEXT[m.intent] || m.intentLabel || '' }}</span>
              <span v-if="m.costMs">· 耗时 {{ fmtMs(m.costMs) }}</span>
              <TraceSteps :trace="m.trace" />
            </div>
            <div v-if="m.errors?.length" class="bs-sub">降级提示：{{ m.errors.join('；') }}</div>
          </div>
        </div>

        <div v-if="sending" class="msg ai">
          <div class="avatar"><el-icon class="is-loading"><Loading /></el-icon></div>
          <div class="bubble">
            <span class="typing">Agent 协作中（{{ engineHint }}）… 已耗时 {{ elapsed }}s</span>
            <el-button link type="danger" size="small" @click="cancelAsk">取消本次</el-button>
            <div class="bs-sub">多节点 + 大模型推理通常需 10~130s，可随时取消</div>
          </div>
        </div>
      </div>

      <div class="composer">
        <el-input v-model="input" type="textarea" :rows="2" resize="none" maxlength="500" show-word-limit
                  placeholder="描述你的阅读需求，Enter 发送，Shift + Enter 换行"
                  @keydown.enter.exact.prevent="send()" />
        <div class="bs-flex mt10" style="justify-content: space-between">
          <div class="bs-flex">
            <el-upload :show-file-list="false" :before-upload="pickImage" accept="image/*">
              <el-button size="small" plain :loading="uploading">
                <el-icon><Picture /></el-icon>&nbsp;上传封面
              </el-button>
            </el-upload>
            <span v-if="image" class="bs-sub">已选：{{ image.split('/').pop() }}
              <el-button link size="small" @click="image = ''">移除</el-button>
            </span>
            <span v-if="!isReader()" class="bs-sub">游客模式（历史只存在本机浏览器标识下）</span>
          </div>
          <div class="bs-flex">
            <el-select v-model="sessionTag" size="small" style="width: 118px">
              <el-option label="推荐话题" value="default" />
              <el-option label="规划话题" value="plan" />
              <el-option label="随便聊聊" value="chat" />
            </el-select>
            <el-button size="small" @click="send('帮我按书架生成一份两周阅读计划')">生成计划</el-button>
            <el-button type="primary" :loading="sending" @click="send()">
              <el-icon><Promotion /></el-icon>&nbsp;发送
            </el-button>
          </div>
        </div>
      </div>
    </section>

    <BookDrawer v-model="drawer.visible" :book-id="drawer.bookId" />
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Plus, User, MagicStick, Calendar, Picture, Promotion, Loading,
  // 修复 DEF-025：ChatDotRound 必须显式导入，否则模板里当未知组件、控制台报解析失败
  ChatLineSquare, Collection, Camera, ChatDotRound
} from '@element-plus/icons-vue'
import MarkdownView from '@/components/MarkdownView.vue'
import TraceSteps from '@/components/TraceSteps.vue'
import BookDrawer from '@/components/BookDrawer.vue'
import { chatApi, visionApi } from '@/api'
import { auth, isReader } from '@/utils/auth'
import { INTENT_TEXT, fmtMs, fmtTime } from '@/utils/format'
import { usePending } from '@/utils/pending'

const route = useRoute()
const router = useRouter()
const sessionId = ref(route.query.session || 'default')
const sessionTag = ref('default')
const messages = ref([])
const sessions = ref([])
const filter = ref('')
const input = ref('')
const image = ref('')
const imagePreview = ref('')
const uploading = ref(false)
const scroller = ref(null)
const drawer = reactive({ visible: false, bookId: 0 })
const last = reactive({ engine: '' })
// 修复 DEF-032：长链路可见耗时 + 可取消
const ask = usePending()
const sending = ask.busy
const elapsed = ask.elapsed

const quicks = [
  { text: '按我的书架再推荐 5 本', icon: Collection },
  { text: '我想两周读完这 3 本书，帮我排计划', icon: Calendar },
  { text: '拍封面找同款书', icon: Camera },
  { text: '我对历史类书不感兴趣，推荐点别的', icon: ChatLineSquare }
]

const engineHint = computed(() => (auth.llmEnabled ? `大模型 ${auth.chatModel || ''}`.trim() : '本地规则引擎'))
const filteredSessions = computed(() =>
  sessions.value.filter((s) => !filter.value || String(s.title || s.sessionId).includes(filter.value))
)

async function loadSessions() {
  // 修复 DEF-003：游客现在也有隔离的会话桶（按 X-Visitor-Id），不再直接跳过
  try {
    sessions.value = (await chatApi.sessions(20)) || []
  } catch {
    sessions.value = []
  }
}

/** 把后端 refs 重建为气泡结构，修复 DEF-018（刷新后结构化结果全丢） */
function fromHistory(rows) {
  const out = []
  ;(rows || []).forEach((m) => {
    const refs = m.refs || {}
    if (m.role === 'user') {
      out.push({ role: 'user', content: m.content, image: '', restored: true })
      return
    }
    const prev = out[out.length - 1]
    if (prev && prev.role === 'user' && refs.imageUrl) prev.image = refs.imageUrl
    const nodes = Number(refs.nodes) || 0
    out.push({
      role: 'ai',
      content: m.content,
      intent: m.intent || refs.intent,
      recommendations: refs.cards || [],
      plan: refs.plan && refs.plan.planId ? refs.plan : null,
      imageInfo: refs.imageInfo || null,
      costMs: refs.costMs || 0,
      engine: refs.engine,
      trace: nodes ? [{ node: 'chain', costMs: refs.costMs || 0, summary: `本轮共 ${nodes} 个节点协作` }] : [],
      restored: true
    })
    if (refs.engine) last.engine = refs.engine
  })
  return out
}

async function loadHistory() {
  try {
    const data = await chatApi.history({ sessionId: sessionId.value, limit: 60 })
    messages.value = fromHistory(data?.list)
  } catch {
    messages.value = []
  }
  scrollToEnd()
}

function watchScroll() {
  watch([() => messages.value.length, sending], () => scrollToEnd())
}

async function scrollToEnd() {
  await nextTick()
  if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight
}

async function send(text) {
  const question = String(text ?? input.value).trim()
  if (!question && !image.value) return ElMessage.warning('说点什么，或上传一张封面')
  if (question.length > 500) return ElMessage.warning('提问不能超过 500 字')
  if (!isReader() && messages.value.length >= 12) ElMessage.info('游客会话较长，登录后保留完整历史')
  messages.value.push({ role: 'user', content: question || '（图片提问）', image: imagePreview.value })
  input.value = ''
  scrollToEnd()
  const config = ask.start()
  try {
    const data = await chatApi.ask({ question, image: image.value, sessionId: sessionId.value }, config)
    messages.value.push({
      role: 'ai',
      content: data.answer,
      recommendations: data.recommendations,
      plan: data.plan,
      imageInfo: data.imageInfo,
      trace: data.trace,
      intent: data.intent,
      intentLabel: data.intentLabel,
      costMs: data.costMs,
      errors: data.errors
    })
    last.engine = data.engine
    image.value = ''
    imagePreview.value = ''
    if (!data.persisted) ElMessage.info('本次对话未保存（游客可登录保留历史）')
    loadSessions()
  } catch (e) {
    if (e?.code !== 'ERR_CANCELED' && !/cancel/i.test(e?.message || '')) {
      messages.value.push({ role: 'ai', content: `请求失败：${e.message || '未知错误'}` })
    }
  } finally {
    ask.stop()
  }
}

function cancelAsk() {
  ask.abort()
  ElMessage.info('已取消本次请求，后端仍会跑完当前节点')
}

async function pickImage(file) {
  uploading.value = true
  try {
    const form = new FormData()
    form.append('file', file)
    const data = await visionApi.upload(form)
    image.value = data.path
    // 修复 DEF-012：上传图走带签名的临时链接，不能再用相对路径直访 /files/image
    imagePreview.value = data.url || ''
    ElMessage.success('图片已上传，可直接发送')
  } catch {
    /* 拦截器已提示 */
  } finally {
    uploading.value = false
  }
  return false
}

function newSession() {
  sessionId.value = `s${Date.now().toString().slice(-8)}`
  messages.value = []
  router.replace({ query: { session: sessionId.value } })
  loadSessions()
  if (!isReader()) ElMessage.info('游客会话仅保留在本机，登录后永久保存')
}

async function switchSession(id) {
  sessionId.value = id
  router.replace({ query: { session: id } })
  await loadHistory()
}

async function clearAll() {
  try {
    await ElMessageBox.confirm('将删除当前身份下的全部对话记录，确认继续？', '清空对话', { type: 'warning' })
    const data = await chatApi.clear('')
    messages.value = []
    loadSessions()
    ElMessage.success(`已清空 ${data?.deleted ?? 0} 条记录`)
  } catch {
    /* 取消或拦截器已提示 */
  }
}

function regen(plan) {
  input.value = `按「${plan.name || '当前目标'}」重新排一份 ${plan.days || 14} 天的计划`
  ElMessage.info('已填入，可直接发送调整')
}

function open(id) {
  drawer.bookId = id
  drawer.visible = true
}

const goPlan = (id) => router.push({ path: '/front/plans', query: { planId: id } })

onMounted(() => {
  watchScroll()
  loadSessions()
  loadHistory()
})
</script>

<style scoped>
.chat {
  display: grid;
  grid-template-columns: 232px 1fr;
  gap: 14px;
  align-items: start;
}
.sessions {
  position: sticky;
  top: 12px;
}
.list {
  max-height: 56vh;
  overflow-y: auto;
  margin-top: 10px;
}
.item {
  padding: 8px 10px;
  border-radius: 8px;
  cursor: pointer;
  font-size: 13px;
}
.item:hover {
  background: var(--bs-primary-soft);
}
.item.active {
  background: var(--bs-primary);
  color: #fff;
}
.item.active .bs-sub {
  color: #dbe6ff;
}
.panel {
  display: flex;
  flex-direction: column;
  min-height: calc(100vh - 132px);
}
.msgs {
  flex: 1;
  overflow-y: auto;
  max-height: calc(100vh - 330px);
  padding-right: 6px;
}
.msg {
  display: flex;
  gap: 10px;
  margin-bottom: 16px;
}
.avatar {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  background: var(--bs-primary-soft);
  color: var(--bs-primary);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.msg.user .avatar {
  background: #e8f7f2;
  color: #199c78;
}
.bubble {
  background: #f7f9fc;
  border-radius: 10px;
  padding: 10px 14px;
  flex: 1;
  min-width: 0;
}
.msg.user .bubble {
  background: #eef4ff;
}
.recs {
  display: grid;
  gap: 8px;
  margin-top: 10px;
}
.rec {
  display: flex;
  gap: 10px;
  align-items: center;
  background: #fff;
  border: 1px solid var(--bs-border);
  border-radius: 10px;
  padding: 8px;
  cursor: pointer;
}
.rec img {
  width: 42px;
  aspect-ratio: 3 / 4;
  object-fit: cover;
  border-radius: 5px;
  background: #eef1f7;
}
.rec-body {
  flex: 1;
  min-width: 0;
}
.score {
  color: var(--bs-accent);
  font-weight: 600;
}
.plan-box {
  margin-top: 10px;
  background: #f2fbf8;
  border: 1px solid #cdeee1;
  border-radius: 10px;
  padding: 10px;
}
.plan-box ul {
  margin: 6px 0 0;
  padding-left: 18px;
  font-size: 13px;
}
.img-info {
  margin-top: 8px;
  font-size: 13px;
}
.img-wrap img {
  max-width: 160px;
  border-radius: 8px;
  margin-top: 8px;
}
.welcome {
  padding: 26px 8px 8px;
}
.quick {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
  gap: 10px;
  margin-top: 14px;
}
.q {
  border: 1px dashed var(--bs-border);
  border-radius: 10px;
  padding: 10px 12px;
  cursor: pointer;
  display: flex;
  gap: 6px;
  align-items: center;
  font-size: 13px;
}
.q:hover {
  border-color: var(--bs-primary);
  color: var(--bs-primary);
}
.typing {
  color: var(--bs-text-sub);
}
.composer {
  border-top: 1px solid var(--bs-border);
  padding-top: 12px;
  margin-top: 10px;
}
.ellipsis {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.grow {
  flex: 1;
}
.bs-title .grow {
  flex: 1;
}
</style>
