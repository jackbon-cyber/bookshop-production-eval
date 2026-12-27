<template>
  <div class="bs-page" v-loading="loading">
    <div class="bs-title">
      <el-icon><PieChart /></el-icon>Agent 节点统计
      <small>统计口径来自 agent_run_log</small>
      <span class="grow"></span>
      <el-radio-group v-model="days" size="small" @change="load">
        <el-radio-button :value="1">今天</el-radio-button>
        <el-radio-button :value="7">近 7 天</el-radio-button>
        <el-radio-button :value="30">近 30 天</el-radio-button>
      </el-radio-group>
      <el-button size="small" @click="load"><el-icon><Refresh /></el-icon>&nbsp;刷新</el-button>
    </div>

    <div class="kpi-grid">
      <div class="kpi"><div class="num">{{ stats.total || 0 }}</div><div class="label">节点执行次数</div></div>
      <div class="kpi"><div class="num">{{ stats.runs || 0 }}</div><div class="label">Agent 运行数</div></div>
      <div class="kpi"><div class="num" :style="{ color: stats.errorCount ? '#e06b7a' : '#199c78' }">{{ stats.errorCount || 0 }}</div><div class="label">异常次数</div></div>
      <div class="kpi"><div class="num">{{ stats.errorRate || 0 }}%</div><div class="label">异常率</div></div>
      <div class="kpi"><div class="num">{{ totalMs }}</div><div class="label">累计耗时(s)</div></div>
    </div>

    <div class="row mt14">
      <section class="bs-card">
        <div class="bs-title"><el-icon><Histogram /></el-icon>节点调用与耗时</div>
        <ChartBox :option="nodeOption" height="290px" />
      </section>
      <section class="bs-card">
        <div class="bs-title"><el-icon><Share /></el-icon>引擎 / 意图分布</div>
        <div class="pie-row">
          <ChartBox :option="engineOption" height="220px" />
          <ChartBox :option="intentOption" height="220px" />
        </div>
      </section>
    </div>

    <div class="row mt14">
      <section class="bs-card">
        <div class="bs-title"><el-icon><Cpu /></el-icon>编排状态（GET /agent/status）</div>
        <el-descriptions :column="2" size="small" border>
          <el-descriptions-item label="推理引擎">
            <el-tag size="small" :type="statusInfo.llmEnabled ? 'success' : 'warning'">
              {{ statusInfo.llmEnabled ? '大模型 + 本地兜底' : '本地规则引擎' }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="对话模型">{{ statusInfo.chatModel || '—' }}</el-descriptions-item>
          <el-descriptions-item label="视觉模型">{{ statusInfo.visionModel || '—' }}</el-descriptions-item>
          <!-- 修复 DEF-040：Embedding 统一用 embedInfo 口径，同时展示供应与当前/上次模式 -->
          <el-descriptions-item label="Embedding">
            {{ statusInfo.embedInfo?.display || statusInfo.embedEngine || '—' }}
            <el-tag v-if="statusInfo.embedInfo?.mode" size="small" effect="plain"
                    :type="statusInfo.embedInfo.mode === 'remote' ? 'success' : 'warning'">
              {{ statusInfo.embedInfo.mode === 'remote' ? '远端' : '本地降级' }}
            </el-tag>
            <div v-if="statusInfo.embedInfo?.lastMode && statusInfo.embedInfo.lastMode !== statusInfo.embedInfo.mode" class="bs-sub">
              上次实际：{{ statusInfo.embedInfo.lastMode === 'remote' ? '远端接口' : '本地哈希降级' }}
            </div>
          </el-descriptions-item>
          <el-descriptions-item label="向量库">
            {{ statusInfo.vector?.docs || 0 }} docs / {{ statusInfo.vector?.dim || 0 }} 维
          </el-descriptions-item>
          <el-descriptions-item label="Checkpointer">{{ statusInfo.checkpointer || '—' }}</el-descriptions-item>
          <el-descriptions-item label="图已编译">{{ statusInfo.compiled ? '是' : '否' }}</el-descriptions-item>
          <el-descriptions-item label="最大轮次">{{ statusInfo.maxRounds ?? '—' }}</el-descriptions-item>
        </el-descriptions>

        <h4 class="sub">降级策略</h4>
        <el-table :data="degradeRows" size="small" border>
          <el-table-column prop="name" label="能力" width="110" />
          <el-table-column prop="value" label="当前实现" />
        </el-table>
      </section>

      <section class="bs-card">
        <div class="bs-title"><el-icon><Tools /></el-icon>工具与节点</div>
        <div v-for="(items, group) in statusInfo.toolGroups || {}" :key="group" class="group">
          <b>{{ NODE_TEXT[group] || group }}</b>
          <div class="bs-flex" style="flex-wrap: wrap">
            <el-tag v-for="t in items" :key="t" size="small" effect="plain">{{ t }}</el-tag>
          </div>
        </div>
        <h4 class="sub">最近异常</h4>
        <div v-if="(stats.recentErrors || []).length" class="errors">
          <div v-for="e in stats.recentErrors" :key="e.id" class="err">
            <div class="bs-flex">
              <el-tag size="small" type="danger">{{ NODE_TEXT[e.node] || e.node }}</el-tag>
              <span class="bs-sub">{{ e.createTime }}</span>
            </div>
            <div>{{ e.error }}</div>
          </div>
        </div>
        <el-empty v-else :image-size="56" description="该时间段内没有异常节点" />
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { PieChart, Refresh, Histogram, Share, Cpu, Tools } from '@element-plus/icons-vue'
import ChartBox from '@/components/ChartBox.vue'
import { agentApi } from '@/api'
import { CAPABILITY_TEXT, INTENT_TEXT, NODE_TEXT } from '@/utils/format'

const loading = ref(false)
const days = ref(7)
const stats = reactive({})
const statusInfo = reactive({})

const totalMs = computed(() =>
  ((stats.nodes || []).reduce((sum, n) => sum + (n.totalMs || 0), 0) / 1000).toFixed(1)
)
// 修复 DEF-037：降级能力名单独用 CAPABILITY_TEXT，不再先查 INTENT_TEXT 造成死分支
const degradeRows = computed(() =>
  Object.entries(statusInfo.degrade || {}).map(([key, value]) => ({ name: CAPABILITY_TEXT[key] || key, value }))
)

const nodeOption = computed(() => {
  const rows = stats.nodes || []
  return {
    grid: { left: 66, right: 40, top: 34, bottom: 26 },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { top: 0 },
    xAxis: { type: 'category', data: rows.map((r) => NODE_TEXT[r.node] || r.node) },
    yAxis: [
      { type: 'value', name: '次数', minInterval: 1, splitLine: { lineStyle: { color: '#eef1f7' } } },
      { type: 'value', name: 'ms' }
    ],
    series: [
      {
        name: '调用次数', type: 'bar', barWidth: 22, data: rows.map((r) => r.count),
        itemStyle: { borderRadius: [5, 5, 0, 0], color: '#2f6fed' }
      },
      { name: '平均耗时', type: 'line', yAxisIndex: 1, smooth: true, data: rows.map((r) => r.avgMs), itemStyle: { color: '#f0a020' } }
    ]
  }
})

function donut(rows, mapper) {
  const data = (rows || []).map((r) => ({ name: mapper(r.name) || r.name, value: r.value }))
  return {
    tooltip: { trigger: 'item' },
    legend: { bottom: 0, type: 'scroll' },
    series: [{
      type: 'pie', radius: ['44%', '70%'], center: ['50%', '42%'],
      itemStyle: { borderRadius: 6, borderColor: '#fff', borderWidth: 2 },
      label: { formatter: '{b} {c}' },
      data: data.length ? data : [{ name: '暂无', value: 1 }]
    }]
  }
}
const engineOption = computed(() => donut(stats.engines, (n) => (n === 'llm' ? '大模型' : '本地规则')))
const intentOption = computed(() => donut(stats.intents, (n) => INTENT_TEXT[n] || n))

async function load() {
  loading.value = true
  try {
    // 两个接口无依赖，并行取；任一失败不阻断另一个
    const [s, t] = await Promise.all([agentApi.stats(days.value), agentApi.status()])
    Object.assign(stats, s || {})
    Object.assign(statusInfo, t || {})
  } catch {
    /* 修复 DEF-016：管理员 token 过期等失败交给拦截器提示 */
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.row {
  display: grid;
  grid-template-columns: 1.35fr 1fr;
  gap: 14px;
}
.pie-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}
.sub {
  margin: 14px 0 8px;
  font-size: 13px;
}
.group {
  margin-bottom: 10px;
}
.errors {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 240px;
  overflow: auto;
}
.err {
  background: #fff5f6;
  border: 1px solid #ffd9de;
  border-radius: 8px;
  padding: 6px 8px;
  font-size: 12px;
}
.grow {
  flex: 1;
}
.bs-title .grow {
  flex: 1;
}
</style>
