<template>
  <div v-if="list.length" class="trace-steps">
    <el-popover placement="top" :width="460" trigger="click" popper-class="trace-popper">
      <template #reference>
        <span class="trace-step pointer">
          <el-icon><Connection /></el-icon>
          Agent 链路：
          <b v-for="(t, i) in list" :key="i">{{ label(t) }}<span v-if="i < list.length - 1"> → </span></b>
          <em>· 共 {{ fmtMs(totalMs) }}</em>
        </span>
      </template>
      <el-timeline>
        <el-timeline-item
          v-for="(t, i) in list"
          :key="i"
          :type="t.status === 'error' ? 'danger' : t.engine === 'llm' ? 'success' : 'primary'"
          :timestamp="t.time || ''"
        >
          <div class="bs-flex">
            <b>{{ NODE_TEXT[t.node] || t.node }}</b>
            <el-tag size="small" :type="t.engine === 'llm' ? 'success' : 'warning'" effect="light">
              {{ t.engine === 'llm' ? '大模型' : '本地规则' }}
            </el-tag>
            <el-tag v-if="t.status && t.status !== 'ok'" size="small" type="danger">{{ t.status }}</el-tag>
            <span class="bs-sub">{{ fmtMs(t.costMs) }}</span>
          </div>
          <div class="summary">{{ t.summary || '—' }}</div>
        </el-timeline-item>
      </el-timeline>
    </el-popover>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { Connection } from '@element-plus/icons-vue'
import { NODE_TEXT, fmtMs } from '@/utils/format'  // 修复 DEF-019：耗时统一走 fmtMs，不再直接显示原始毫秒数

const props = defineProps({ trace: { type: Array, default: () => [] } })

const list = computed(() => props.trace || [])
const totalMs = computed(() => list.value.reduce((sum, t) => sum + (Number(t.costMs) || 0), 0))
const label = (t) => NODE_TEXT[t.node] || t.node
</script>

<style scoped>
.summary {
  color: var(--bs-text-sub);
  font-size: 12px;
  margin-top: 2px;
  word-break: break-all;
}
em {
  font-style: normal;
  color: var(--bs-text-sub);
}
</style>
