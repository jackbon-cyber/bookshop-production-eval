<template>
  <el-tooltip :content="tip" placement="bottom">
    <el-tag :type="enabled ? 'success' : 'warning'" effect="dark" round size="small">
      <el-icon style="vertical-align: -2px"><MagicStick /></el-icon>
      {{ enabled ? `大模型 · ${auth.chatModel || 'LLM'}` : '本地规则引擎 · 离线可用' }}
    </el-tag>
  </el-tooltip>
</template>

<script setup>
import { computed } from 'vue'
import { MagicStick } from '@element-plus/icons-vue'
import { auth } from '@/utils/auth'

const props = defineProps({ engine: { type: String, default: '' } })

// 优先用接口返回的单次引擎（如 /chat/ask 的 engine），否则用全局状态
const enabled = computed(() => (props.engine ? props.engine === 'llm' : auth.llmEnabled))

const tip = computed(() =>
  auth.llmEnabled
    ? '已配置大模型 Key：意图路由 / 重排 / 识图走 LLM，失败自动回落本地规则'
    : '未配置 LLM_API_KEY：全系统降级为本地规则引擎 + 本地向量检索，接口照常返回有意义结果'
)
</script>
