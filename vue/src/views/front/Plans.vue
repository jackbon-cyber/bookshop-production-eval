<template>
  <div class="bs-page">
    <section class="bs-card">
      <div class="bs-title">
        <el-icon><Calendar /></el-icon>阅读计划
        <small>说一句「两周读完这 3 本书」→ 解析周期 / 时长 / 书目，按约 1 页每分钟切分逐日任务</small>
      </div>

      <div class="gen">
        <!-- 修复 DEF-020：textarea 里的 Enter 应当换行，不再直接触发后台生成 -->
        <el-input v-model="form.goal" type="textarea" :rows="2" resize="none" maxlength="200" show-word-limit
                  placeholder="例如：我想用两周时间读完《深入理解计算机系统》和这两本操作系统书，每天大概 40 分钟" />
        <div class="bs-flex mt10" style="flex-wrap: wrap">
          <el-select v-model="form.bookIds" multiple filterable remote reserve-keyword :remote-method="searchBooks"
                     :loading="bookLoading" placeholder="选择书目（留空则由语义检索自动挑 3 本）" style="width: 100%">
            <el-option v-for="b in options" :key="b.id" :label="`${b.title}（${b.author || '佚名'}）`" :value="b.id" />
          </el-select>
        </div>
        <div class="bs-flex mt10" style="flex-wrap: wrap">
          <span class="bs-sub">天数</span>
          <el-input-number v-model="form.days" :min="1" :max="60" size="small" />
          <span class="bs-sub">每天分钟</span>
          <el-input-number v-model="form.dailyMinutes" :min="5" :max="240" :step="5" size="small" />
          <span class="bs-sub">聚焦书目 ≤ 3 本，天数自动裁剪到 1~60</span>
          <span class="grow"></span>
          <el-button type="primary" :loading="generating" @click="generate">
            <el-icon><MagicStick /></el-icon>&nbsp;生成计划
          </el-button>
        </div>
        <div class="presets">
          <span class="bs-sub">快捷：</span>
          <el-tag v-for="p in presets" :key="p" size="small" effect="plain" class="pointer"
                  @click="form.goal = p">{{ p }}</el-tag>
        </div>
      </div>
    </section>

    <section class="bs-card mt14">
      <div class="bs-title">
        <el-icon><Tickets /></el-icon>我的计划
        <small>共 {{ total }} 个</small>
      </div>
      <div v-loading="loading">
        <div v-if="list.length" class="plan-grid">
          <div v-for="p in list" :key="p.id" class="plan">
            <div class="bs-flex" style="justify-content: space-between">
              <b class="pointer" @click="openDetail(p.id)">{{ p.name }}</b>
              <el-tag size="small" :type="p.status === 'finished' ? 'success' : 'warning'">
                {{ p.status === 'finished' ? '已完成' : '进行中' }}
              </el-tag>
            </div>
            <div class="bs-sub ellipsis">{{ p.goal || '—' }}</div>
            <div class="bs-flex mt10" style="flex-wrap: wrap">
              <el-tag size="small" effect="plain">{{ p.days }} 天</el-tag>
              <el-tag size="small" effect="plain">{{ p.dailyMinutes }} 分钟/天</el-tag>
              <el-tag size="small" effect="plain">{{ p.taskCount }} 项任务</el-tag>
              <el-tag size="small" :type="p.source === 'llm' ? 'success' : 'info'">
                {{ p.source === 'llm' ? '大模型编排' : '规则排期' }}
              </el-tag>
            </div>
            <div class="covers mt10">
              <img v-for="b in (p.books || []).slice(0, 5)" :key="b.id" :src="b.cover" :alt="b.title"
                   :title="b.title" />
            </div>
            <el-progress :percentage="Number(p.progress) || 0" :stroke-width="10" class="mt10" />
            <div class="bs-flex mt10" style="justify-content: space-between">
              <span class="bs-sub">{{ p.checkedCount }}/{{ p.taskCount }} 已打卡 · {{ p.createTime }}</span>
              <div>
                <el-button link type="primary" size="small" @click="openDetail(p.id)">打卡</el-button>
                <el-button link type="danger" size="small" @click="remove(p)">删除</el-button>
              </div>
            </div>
          </div>
        </div>
        <el-empty v-else description="还没有计划，用上面一句话生成一个" />
      </div>
    </section>

    <el-drawer v-model="detail.visible" size="560px" :title="detail.plan?.name || '计划详情'">
      <div v-loading="detail.loading">
        <template v-if="detail.plan">
          <el-descriptions :column="3" size="small" border>
            <el-descriptions-item label="周期">{{ detail.plan.days }} 天</el-descriptions-item>
            <el-descriptions-item label="每天">{{ detail.plan.dailyMinutes }} 分钟</el-descriptions-item>
            <el-descriptions-item label="总时长">{{ detail.plan.totalMinutes }} 分钟</el-descriptions-item>
            <el-descriptions-item label="进度">{{ detail.plan.progress }}%</el-descriptions-item>
            <el-descriptions-item label="打卡">{{ detail.plan.checkedCount }}/{{ detail.plan.taskCount }}</el-descriptions-item>
            <el-descriptions-item label="今天">{{ detail.today }}</el-descriptions-item>
          </el-descriptions>

          <div class="covers mt14">
            <div v-for="b in detail.plan.books || []" :key="b.id" class="cover-item">
              <img :src="b.cover" :alt="b.title" />
              <span class="ellipsis">{{ b.title }}</span>
            </div>
          </div>

          <div class="bs-flex mt14">
            <b>逐日任务</b>
            <span class="grow"></span>
            <el-button size="small" @click="checkToday">打卡今天全部</el-button>
          </div>
          <el-collapse v-model="detail.openDays" class="mt10">
            <el-collapse-item v-for="d in detail.days" :key="d.dayIndex" :name="d.dayIndex">
              <template #title>
                <div class="bs-flex">
                  <el-tag size="small" :type="d.checked >= d.tasks.length ? 'success' : 'info'">
                    Day {{ d.dayIndex }}
                  </el-tag>
                  <span class="bs-sub">{{ d.date || '—' }}</span>
                  <span class="bs-sub">{{ d.checked }}/{{ d.tasks.length }} 完成</span>
                  <span class="bs-sub">共 {{ d.tasks.reduce((s, t) => s + (t.pages || 0), 0) }} 页</span>
                </div>
              </template>
              <div v-for="t in d.tasks" :key="t.id" class="task">
                <el-checkbox :model-value="!!t.checked" @change="(v) => checkin(t, v)">
                  <span :class="{ done: t.checked }">《{{ t.bookTitle }}》{{ t.task || '' }}</span>
                  <span class="bs-sub"> · {{ t.pages }} 页 / {{ t.minutes }} 分钟</span>
                </el-checkbox>
                <div v-if="t.checkTime" class="bs-sub">打卡于 {{ t.checkTime }}</div>
              </div>
            </el-collapse-item>
          </el-collapse>
        </template>
      </div>
    </el-drawer>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Calendar, Tickets, MagicStick } from '@element-plus/icons-vue'
import { bookApi, planApi } from '@/api'

const route = useRoute()
const loading = ref(false)
const generating = ref(false)
const bookLoading = ref(false)
const list = ref([])
const total = ref(0)
const options = ref([])
const form = reactive({ goal: '', bookIds: [], days: 14, dailyMinutes: 40 })
const detail = reactive({ visible: false, loading: false, plan: null, days: [], today: '', openDays: [] })

const presets = [
  '两周读完这 3 本书，每天 40 分钟',
  '5 天干完《深入理解计算机系统》，每天 1 小时',
  '一个月读完 3 本机器学习入门书'
]

async function load() {
  loading.value = true
  try {
    const data = await planApi.list({ pageNum: 1, pageSize: 20 })
    list.value = data.list || []
    total.value = data.total || 0
  } catch {
    /* 拦截器已提示 */
  } finally {
    loading.value = false
  }
}

async function searchBooks(keyword) {
  bookLoading.value = true
  try {
    const data = await bookApi.page({ keyword, pageSize: 20, sortBy: 'heat' })
    options.value = (data.list || []).map((b) => ({ id: b.id, title: b.title, author: b.author }))
  } catch {
    options.value = []
  } finally {
    bookLoading.value = false
  }
}

async function generate() {
  // 修复 DEF-017：空目标先在前端拦住，不再把无效请求丢给后端
  if (!form.goal.trim() && !form.bookIds.length) {
    return ElMessage.warning('请说一句阅读目标，或先选择书目')
  }
  if (form.goal.trim().length && form.goal.trim().length < 4) {
    return ElMessage.warning('阅读目标太短，至少写 4 个字')
  }
  generating.value = true
  try {
    const data = await planApi.generate({ goal: form.goal, bookIds: form.bookIds, days: form.days, dailyMinutes: form.dailyMinutes })
    ElMessage.success(`已生成 ${data.plan.days} 天 / ${data.tasks.length} 项任务（${data.engine === 'llm' ? '大模型' : '规则排期'}）`)
    load()
    openDetail(data.plan.id)
  } catch {
    /* 拦截器已提示 */
  } finally {
    generating.value = false
  }
}

async function openDetail(id) {
  detail.visible = true
  detail.loading = true
  detail.openDays = []
  try {
    const data = await planApi.detail(id)
    detail.plan = data.plan
    detail.days = data.days || []
    detail.today = data.today
    const today = detail.days.find((d) => d.date === data.today)
    detail.openDays = today ? [today.dayIndex] : (detail.days[0]?.dayIndex ?? [])
  } catch {
    detail.plan = null
  } finally {
    detail.loading = false
  }
}

async function checkin(task, checked) {
  try {
    const data = await planApi.checkin(task.id, checked ? 1 : 0)
    task.checked = data.checked
    detail.plan.progress = data.progress
    detail.plan.checkedCount = data.done
    detail.openDays = Array.from(new Set([...detail.openDays, ...detail.days.map((d) => d.dayIndex)]))
    // 修复 DEF-036：取消打卡也要有明确反馈，不能“静悄悄”变了进度
    ElMessage.success(checked ? `《${task.bookTitle || '任务'}》已打卡` : `已取消《${task.bookTitle || '任务'}》的打卡`)
    load()
  } catch {
    /* 拦截器已提示 */
  }
}

async function checkToday() {
  const day = detail.days.find((d) => d.date === detail.today) || detail.days[0]
  if (!day) return ElMessage.info('该计划暂无任务')
  const pending = day.tasks.filter((t) => !t.checked)
  if (!pending.length) return ElMessage.info('今天的任务已经全部打卡')
  try {
    for (const task of pending) {
      const data = await planApi.checkin(task.id, 1)
      task.checked = 1
      detail.plan.progress = data.progress
      detail.plan.checkedCount = data.done
    }
    ElMessage.success(`已打卡 ${pending.length} 项`)
    load()
  } catch {
    /* 拦截器已提示 */
  }
}

async function remove(plan) {
  try {
    // 修复 DEF-016：ElMessageBox 点「取消」会 reject，必须接住
    await ElMessageBox.confirm(`删除「${plan.name}」及其全部逐日任务？`, '提示', { type: 'warning' })
    await planApi.remove(plan.id)
    ElMessage.success('计划已删除')
    load()
  } catch {
    /* 取消或接口失败（拦截器已提示） */
  }
}

onMounted(() => {
  if (route.query.goal) form.goal = String(route.query.goal)
  if (route.query.bookIds) {
    form.bookIds = String(route.query.bookIds).split(',').map(Number).filter(Boolean)
  }
  if (route.query.planId) openDetail(Number(route.query.planId))
  // 修复 DEF-021：原先 bookIds 分支与末尾各调一次，同一时间重复请求 /book/selectPage
  searchBooks('')
  load()
})
</script>

<style scoped>
.gen {
  background: #f8fafd;
  border-radius: 10px;
  padding: 12px;
}
.presets {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 10px;
}
.plan-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 12px;
}
.plan {
  border: 1px solid var(--bs-border);
  border-radius: 10px;
  padding: 12px;
}
.covers {
  display: flex;
  gap: 6px;
}
.covers img {
  width: 40px;
  aspect-ratio: 3 / 4;
  object-fit: cover;
  border-radius: 4px;
  background: #eef1f7;
}
.cover-item {
  width: 62px;
  font-size: 12px;
}
.cover-item img {
  width: 100%;
  aspect-ratio: 3 / 4;
  object-fit: cover;
  border-radius: 5px;
}
.task {
  padding: 6px 0;
  border-bottom: 1px dashed var(--bs-border);
  font-size: 13px;
}
.done {
  text-decoration: line-through;
  color: var(--bs-text-sub);
}
.ellipsis {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.grow {
  flex: 1;
}
.bs-title .grow,
.gen .grow {
  flex: 1;
}
</style>
