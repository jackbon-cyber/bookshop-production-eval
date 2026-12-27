<template>
  <div class="bs-page" v-loading="loading">
    <div class="bs-title">
      <el-icon><DataLine /></el-icon>运营大屏
      <small>数据生成于 {{ data.generatedAt || '—' }}</small>
      <span class="grow"></span>
      <el-button size="small" :loading="loading" @click="load">
        <el-icon><Refresh /></el-icon>&nbsp;刷新
      </el-button>
    </div>

    <el-alert v-if="error" :title="error" type="error" show-icon closable class="mb10" @close="error = ''" />

    <div class="kpi-grid">
      <div v-for="k in kpis" :key="k.label" class="kpi">
        <div class="num" :style="{ color: k.color }">{{ k.value }}</div>
        <div class="label">{{ k.label }}</div>
        <div v-if="k.extra" class="bs-sub">{{ k.extra }}</div>
      </div>
    </div>

    <div class="row three mt14">
      <section class="bs-card">
        <div class="bs-title"><el-icon><TrendCharts /></el-icon>近 7 天对话趋势</div>
        <ChartBox :option="trendOption" height="250px" />
      </section>
      <section class="bs-card">
        <!-- 修复 DEF-023：书架与计划属于两个指标域，不再塞进同一张饼图 -->
        <div class="bs-title"><el-icon><PieChart /></el-icon>书架状态分布</div>
        <ChartBox :option="shelfOption" height="250px" />
      </section>
      <section class="bs-card">
        <div class="bs-title"><el-icon><Calendar /></el-icon>阅读计划状态分布</div>
        <ChartBox :option="planOption" height="250px" />
      </section>
    </div>

    <div class="row mt14">
      <section class="bs-card">
        <div class="bs-title"><el-icon><Histogram /></el-icon>图书分类 TOP12</div>
        <ChartBox :option="categoryOption" height="260px" />
      </section>
      <section class="bs-card">
        <div class="bs-title"><el-icon><ChatLineSquare /></el-icon>意图分布（近 7 天）</div>
        <ChartBox :option="intentOption" height="260px" />
      </section>
    </div>

    <div class="row mt14">
      <section class="bs-card">
        <div class="bs-title"><el-icon><Star /></el-icon>热门图书 TOP8</div>
        <div class="hot">
          <div v-for="(b, i) in data.hot || []" :key="b.id" class="hot-item" @click="open(b.id)">
            <span class="rank" :class="i < 3 ? 'top' : ''">{{ i + 1 }}</span>
            <img :src="fullUrl(b.cover)" :alt="b.title" />
            <div class="hot-body">
              <b>{{ b.title }}</b>
              <div class="bs-sub">{{ b.author }} · {{ b.category }}</div>
            </div>
            <div class="hot-num">
              <span>★ {{ Number(b.rating || 0).toFixed(1) }}</span>
              <em>{{ b.heat }} 热</em>
            </div>
          </div>
          <el-empty v-if="!(data.hot || []).length" :image-size="60" description="暂无图书" />
        </div>
      </section>

      <section class="bs-card">
        <div class="bs-title">
          <el-icon><Cpu /></el-icon>Agent 节点执行统计
          <small>近 7 天 agent_run_log</small>
        </div>
        <ChartBox :option="nodeOption" height="180px" />
        <el-table :data="data.nodes || []" size="small" class="mt10">
          <el-table-column label="节点" prop="node">
            <template #default="{ row }">{{ NODE_TEXT[row.node] || row.node }}</template>
          </el-table-column>
          <el-table-column label="调用次数" prop="count" width="100" />
          <el-table-column label="平均耗时" width="110">
            <template #default="{ row }">{{ fmtMs(row.avgMs) }}</template>
          </el-table-column>
        </el-table>
        <div class="bs-flex mt10" style="flex-wrap: wrap">
          <span class="bs-sub">引擎占比：</span>
          <el-tag v-for="e in data.engines || []" :key="e.name" size="small"
                  :type="e.name === 'llm' ? 'success' : 'warning'" effect="plain">
            {{ e.name === 'llm' ? '大模型' : '本地规则' }} {{ e.value }}
          </el-tag>
          <el-tag size="small" effect="plain">向量库 {{ vector.docs }} docs / {{ vector.dim }} 维</el-tag>
          <el-tag size="small" effect="plain">{{ vector.engine }}</el-tag>
        </div>
      </section>
    </div>

    <BookDrawer v-model="drawer.visible" :book-id="drawer.bookId" />
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import {
  DataLine, Refresh, TrendCharts, PieChart, Histogram, ChatLineSquare, Star, Cpu, Calendar
} from '@element-plus/icons-vue'
import ChartBox from '@/components/ChartBox.vue'
import BookDrawer from '@/components/BookDrawer.vue'
import { dashboardApi } from '@/api'
import { NODE_TEXT, INTENT_TEXT, SHELF_TEXT, fmtMs } from '@/utils/format'
import { fullUrl } from '@/utils/request'

const PLAN_TEXT = { running: '进行中', finished: '已完成', paused: '暂停' }

const loading = ref(false)
const error = ref('')
const data = reactive({})
const drawer = reactive({ visible: false, bookId: 0 })

const vector = computed(() => data.kpi?.vector || {})
const kpis = computed(() => {
  const k = data.kpi || {}
  return [
    { label: '图书总数', value: k.books ?? '—', color: '#2f6fed' },
    { label: '读者账号', value: k.readers ?? '—', color: '#199c78' },
    { label: '书架记录', value: k.shelfRecords ?? '—' },
    { label: '阅读计划', value: k.plans ?? '—', extra: `${k.tasksChecked ?? 0}/${k.planTasks ?? 0} 任务已打卡` },
    { label: '近 7 天提问', value: k.chats7d ?? '—', color: '#f0a020', extra: `累计消息 ${k.messages ?? 0}` },
    { label: '长期记忆', value: k.memories ?? '—' },
    { label: 'Agent 运行', value: k.agentRuns ?? '—', extra: '近 7 天 runId 去重' },
    { label: '公告', value: k.notices ?? '—' },
    { label: '书库均分', value: k.avgRating ?? '—', color: '#e06b7a' },
    {
      label: '推理引擎', value: k.llmEnabled ? 'LLM' : '规则', color: k.llmEnabled ? '#199c78' : '#f0a020',
      extra: k.engine || ''
    }
  ]
})

const trendOption = computed(() => ({
  grid: { left: 44, right: 24, top: 34, bottom: 28 },
  tooltip: { trigger: 'axis' },
  legend: { data: ['提问数', '活跃读者'], right: 0, top: 0 },
  xAxis: { type: 'category', boundaryGap: false, data: (data.trend || []).map((t) => t.date) },
  yAxis: { type: 'value', minInterval: 1, splitLine: { lineStyle: { color: '#eef1f7' } } },
  series: [
    {
      name: '提问数', type: 'line', smooth: true, areaStyle: { opacity: 0.15 },
      data: (data.trend || []).map((t) => t.count)
    },
    {
      name: '活跃读者', type: 'line', smooth: true,
      data: (data.trend || []).map((t) => t.users)
    }
  ]
}))

function pie(rows, mapper) {
  const list = (rows || []).map((r) => ({ name: mapper(r.name) || r.name, value: r.value }))
  return {
    tooltip: { trigger: 'item' },
    legend: { type: 'scroll', bottom: 0 },
    series: [{
      type: 'pie', radius: ['42%', '68%'], center: ['50%', '44%'], avoidLabelOverlap: true,
      itemStyle: { borderRadius: 6, borderColor: '#fff', borderWidth: 2 },
      label: { formatter: '{b}\n{d}%' },
      data: list.length ? list : [{ name: '暂无数据', value: 1 }]
    }]
  }
}

const shelfOption = computed(() => pie(data.shelf, (n) => SHELF_TEXT[n] || n))
const planOption = computed(() => pie(data.plans, (n) => PLAN_TEXT[n] || n))
const intentOption = computed(() => pie(data.intents, (n) => INTENT_TEXT[n] || n))

const categoryOption = computed(() => {
  const rows = data.categories || []
  return {
    grid: { left: 76, right: 26, top: 14, bottom: 24 },
    tooltip: { trigger: 'axis' },
    xAxis: { type: 'value', splitLine: { lineStyle: { color: '#eef1f7' } } },
    yAxis: { type: 'category', inverse: true, data: rows.map((r) => r.name) },
    series: [{
      type: 'bar', barWidth: 12, data: rows.map((r) => r.value),
      itemStyle: { borderRadius: [0, 6, 6, 0], color: '#33c7a5' }
    }]
  }
})

const nodeOption = computed(() => {
  const rows = data.nodes || []
  return {
    grid: { left: 62, right: 20, top: 12, bottom: 24 },
    tooltip: { trigger: 'axis' },
    legend: { data: ['调用次数', '平均耗时(ms)'], top: 0, right: 0 },
    xAxis: { type: 'category', data: rows.map((r) => NODE_TEXT[r.node] || r.node) },
    yAxis: [{ type: 'value', minInterval: 1, splitLine: { lineStyle: { color: '#eef1f7' } } }, { type: 'value' }],
    series: [
      { name: '调用次数', type: 'bar', barWidth: 16, data: rows.map((r) => r.count), itemStyle: { borderRadius: [4, 4, 0, 0] } },
      { name: '平均耗时(ms)', type: 'line', yAxisIndex: 1, smooth: true, data: rows.map((r) => r.avgMs) }
    ]
  }
})

async function load() {
  loading.value = true
  try {
    Object.assign(data, await dashboardApi.overview())
    error.value = ''
  } catch {
    // 修复 DEF-016：失败不再静默 closeAll，给出可重试的空态提示
    error.value = '大屏数据加载失败，请检查服务是否就绪后重试'
  } finally {
    loading.value = false
  }
}

function open(id) {
  drawer.bookId = id
  drawer.visible = true
}

onMounted(load)
</script>

<style scoped>
.grow {
  flex: 1;
}
.bs-title .grow {
  flex: 1;
}
.row {
  display: grid;
  grid-template-columns: 1.5fr 1fr;
  gap: 14px;
}
.row.three {
  grid-template-columns: 1.4fr 1fr 1fr;
}
@media (max-width: 1280px) {
  .row.three {
    grid-template-columns: 1fr 1fr;
  }
}
.hot {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.hot-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 5px 6px;
  border-radius: 8px;
  cursor: pointer;
}
.hot-item:hover {
  background: var(--bs-primary-soft);
}
.hot-item img {
  width: 30px;
  aspect-ratio: 3 / 4;
  object-fit: cover;
  border-radius: 3px;
  background: #eef1f7;
}
.hot-body {
  flex: 1;
  min-width: 0;
}
.rank {
  width: 20px;
  text-align: center;
  color: var(--bs-text-sub);
  font-weight: 700;
}
.rank.top {
  color: #e06b7a;
}
.hot-num {
  text-align: right;
  font-size: 12px;
}
.hot-num span {
  color: var(--bs-accent);
  font-weight: 600;
  display: block;
}
.hot-num em {
  font-style: normal;
  color: var(--bs-text-sub);
}
</style>
