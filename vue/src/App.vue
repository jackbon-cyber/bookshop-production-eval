<template>
  <router-view v-slot="{ Component }">
    <transition name="fade" mode="out-in">
      <component :is="Component" />
    </transition>
  </router-view>
</template>

<script setup>
import { onMounted } from 'vue'
import { llmApi } from '@/api'
import { setEngine } from '@/utils/auth'

// 顶栏需要展示当前引擎（大模型 / 本地规则），启动时拉一次；接口不可用时不阻断页面
onMounted(async () => {
  try {
    setEngine(await llmApi.status())
  } catch {
    setEngine({ llmEnabled: false, chatModel: '' })
  }
})
</script>

<style>
.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.18s ease;
}
.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}
</style>
