<template>
  <div class="bs-page">
    <section class="bs-card">
      <div class="bs-title">
        <el-icon><Tickets /></el-icon>Agent 运行日志
        <small>每个节点执行写一条 agent_run_log（node / intent / 输入输出 / tool_calls / 耗时）</small>
        <span class="grow"></span>
        <el-button size="small" @click="load"><el-icon><Refresh /></el-icon>&nbsp;刷新</el-button>
        <el-button size="small" type="primary" plain @click="router.push('/manager/agent-stats')">节点统计</el-button>
      </div>

      <div class="bs-toolbar">
        <el-select v-model="query.node" placeholder="全部节点" clearable style="width: 150px" @change="reload">
          <el-option v-for="n in NODE_LIST" :key="n" :label="NODE_TEXT[n]" :value="n" />
        </el-select>
        <el-input v-model="query.sessionId" placeholder="会话 ID" clearable style="width: 170px" @keyup.enter="reload" />
        <el-input v-model="query.runId" placeholder="运行 ID（runId）" clearable style="width: 230px" @keyup.enter="reload" />
        <el-button type="primary" plain @click="reload"><el-icon><Search /></el-icon>&nbsp;查询</el-button>
        <el-button text @click="reset">重置</el-button>
        <el-select v-model="auto" style="width: 128px" @change="toggleAuto">
          <el-option label="不自动刷新" :value="0" />
          <el-option label="3s 自动刷新" :value="3000" />
          <el-option label="10s 自动刷新" :value="10000" />
        </el-select>
      </div>

      <el-alert v-if="error" class="mb10" type="error" show-icon :closable="false" :title="error" />
      <el-table :data="list" v-loading="loading" size="small" border stripe>
        <el-table-column type="expand">
          <template #default="{ row }">
            <div class="json">
              <div><span class="k">inputs</span><pre>{{ pretty(row.inputs) }}</pre></div>
              <div><span class="k">outputs</span><pre>{{ pretty(row.outputs) }}</pre></div>
              <div><span class="k">tool_calls</span><pre>{{ pretty(row.toolCalls) }}</pre></div>
              <div v-if="row.error"><span class="k err">error</span><pre>{{ row.error }}</pre></div>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="id" label="ID" width="66" />
        <el-table-column label="节点" width="106">
          <template #default="{ row }">
            <el-tag size="small" :type="NODE_TAG[row.node] || 'info'" effect="light">{{ NODE_TEXT[row.node] || row.node }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="意图" width="96">
          <template #default="{ row }">{{ INTENT_TEXT[row.intent] || row.intent || '—' }}</template>
        </el-table-column>
        <el-table-column label="引擎" width="84">
          <template #default="{ row }">
            <el-tag size="small" :type="row.engine === 'llm' ? 'success' : 'warning'" effect="plain">
              {{ row.engine === 'llm' ? '大模型' : '本地规则' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="76">
          <template #default="{ row }">
            <el-tag size="small" :type="row.status === 'error' ? 'danger' : 'success'">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="耗时" width="80">
          <template #default="{ row }">{{ fmtMs(row.costMs) }}</template>
        </el-table-column>
        <el-table-column prop="sessionId" label="会话" width="130" show-overflow-tooltip />
        <el-table-column prop="userId" label="读者" width="70" />
        <el-table-column label="输出摘要" min-width="200">
          <template #default="{ row }">
            <span class="ellipsis">{{ row.error || digest(row.outputs) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="createTime" label="时间" width="150" />
        <el-table-column label="操作" width="90" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openRun(row.runId)">本次运行</el-button>
          </template>
        </el-table-column>
      </el-table>

      <el-pagination class="mt14" background layout="prev, pager, next, sizes, total" :total="total"
                     v-model:current-page="query.pageNum" v-model:page-size="query.pageSize"
                     :page-sizes="[20, 50, 100]" @change="load" />
    </section>

    <el-drawer v-model="run.visible" size="700px" :title="`运行链路 ${run.runId}`">
      <div v-loading="run.loading">
        <el-descriptions v-if="run.data" :column="4" size="small" border>
          <el-descriptions-item label="意图">{{ INTENT_TEXT[run.data.intent] || run.data.intent }}</el-descriptions-item>
          <el-descriptions-item label="读者">#{{ run.data.userId }}</el-descriptions-item>
          <el-descriptions-item label="会话">{{ run.data.sessionId }}</el-descriptions-item>
          <el-descriptions-item label="总耗时">{{ fmtMs(run.data.totalMs) }}</el-descriptions-item>
        </el-descriptions>

        <ChartBox v-if="run.data?.steps?.length" :option="runOption" height="210px" class="mt14" />

        <el-timeline class="mt14">
          <el-timeline-item v-for="s in run.data?.steps || []" :key="s.id"
                            :type="s.status === 'error' ? 'danger' : s.engine === 'llm' ? 'success' : 'primary'"
                            :timestamp="s.createTime">
            <div class="bs-flex">
              <b>{{ NODE_TEXT[s.node] || s.node }}</b>
              <el-tag size="small" :type="s.engine === 'llm' ? 'success' : 'warning'" effect="plain">
                {{ s.engine === 'llm' ? '大模型' : '本地规则' }}
              </el-tag>
              <span class="bs-sub">{{ fmtMs(s.costMs) }}</span>
            </div>
            <div class="bs-sub">{{ digest(s.outputs) }}</div>
            <el-collapse v-if="s.inputs || s.toolCalls" class="mini">
              <el-collapse-item title="输入 / 工具调用" name="1">
                <pre class="pre">{{ pretty(s.inputs) }}</pre>
                <pre class="pre">{{ pretty(s.toolCalls) }}</pre>
                <pre v-if="s.outputs" class="pre">{{ pretty(s.outputs) }}</pre>
              </el-collapse-item>
            </el-collapse>
          </el-timeline-item>
        </el-timeline>
      </div>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Tickets, Refresh, Search } from '@element-plus/icons-vue'
import ChartBox from '@/components/ChartBox.vue'
import { agentApi } from '@/api'
import { INTENT_TEXT, NODE_LIST, NODE_TEXT, fmtMs } from '@/utils/format'

const NODE_TAG = { supervisor: 'primary', profile: 'success', retriever: 'warning', planner: 'info', multimodal: 'danger', reviewer: 'primary' }

const router = useRouter()
const loading = ref(false)
const list = ref([])
const total = ref(0)
const auto = ref(0)
const error = ref('')
let timer = null
const query = reactive({ node: '', sessionId: '', runId: '', pageNum: 1, pageSize: 20 })
const run = reactive({ visible: false, loading: false, runId: '', data: null })

const runOption = computed(() => {
  const steps = run.data?.steps || []
  return {
    grid: { left: 74, right: 26, top: 20, bottom: 26 },
    tooltip: { trigger: 'axis' },
    xAxis: { type: 'value', name: 'ms', splitLine: { lineStyle: { color: '#eef1f7' } } },
    yAxis: { type: 'category', inverse: true, data: steps.map((s) => NODE_TEXT[s.node] || s.node) },
    series: [{
      type: 'bar', barWidth: 12, data: steps.map((s) => s.costMs || 0),
      itemStyle: {
        borderRadius: [0, 6, 6, 0],
        color: (p) => (steps[p.dataIndex]?.engine === 'llm' ? '#199c78' : '#2f6fed')
      }
    }]
  }
})

function pretty(value) {
  if (!value) return '—'
  if (typeof value === 'string') {
    try {
      return JSON.stringify(JSON.parse(value), null, 2)
    } catch {
      return value
    }
  }
  return JSON.stringify(value, null, 2)
}

/** 节点输出摘要：与 agent/tracing._summary 一致的展示口径 */
function digest(outputs) {
  const o = outputs || {}
  if (o.answer) return String(o.answer).replace(/\s+/g, ' ').slice(0, 90)
  if (o.next) return `next: ${o.next}${o.intent ? ' / intent: ' + o.intent : ''}`
  if (o.recommendations) return `召回图书 ${o.recommendations.length} 本`
  if (o.plan) return `plan #${o.plan.planId} days ${o.plan.days} tasks ${(o.plan.tasks || []).length}`
  if (o.profile) return `画像偏好 ${JSON.stringify(o.profile.topCategories || o.profile)}`.slice(0, 90)
  if (o.imageInfo) return `识图 ${o.imageInfo.title || o.imageInfo.engine || ''}`
  if (o.image) return `图片 ${o.image}`
  return Object.keys(o).filter((k) => k !== 'done').join(', ') || '—'
}

async function load() {
  loading.value = true
  try {
    const data = await agentApi.logs(query)
    list.value = data.list || []
    total.value = data.total || 0
    error.value = ''
  } catch (e) {
    // 修复 DEF-016：自动刷新轮询失败不能变成 unhandled rejection
    error.value = e?.message || '日志加载失败'
    if (auto.value) toggleAuto(0) // 修复 DEF-016：连续失败时停掉轮询，避免反复弹提示
  } finally {
    loading.value = false
  }
}

function reload() {
  query.pageNum = 1
  load()
}

function reset() {
  Object.assign(query, { node: '', sessionId: '', runId: '', pageNum: 1 })
  load()
}

async function openRun(runId) {
  run.visible = true
  run.loading = true
  run.runId = runId
  run.data = null // 避免残留上一次的链路被误读
  try {
    run.data = await agentApi.logDetail(runId)
  } catch {
    /* 修复 DEF-016：拦截器已提示，这里只需收起 loading */
  } finally {
    run.loading = false
  }
}

function toggleAuto(value) {
  clearInterval(timer)
  timer = null
  auto.value = value || 0
  if (value) timer = setInterval(load, value)
}

onMounted(load)
onBeforeUnmount(() => clearInterval(timer))
</script>

<style scoped>
.json {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 10px;
  padding: 6px 12px;
}
.json .k {
  font-size: 12px;
  color: var(--bs-primary);
  font-weight: 600;
}
.json .k.err {
  color: #d0455a;
}
pre {
  margin: 4px 0 0;
  background: #f7f9fc;
  border-radius: 6px;
  padding: 8px;
  font-size: 12px;
  max-height: 220px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-all;
}
.pre {
  margin-bottom: 6px;
}
.ellipsis {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.mini {
  margin-top: 4px;
}
.grow {
  flex: 1;
}
.bs-title .grow {
  flex: 1;
}
</style>
