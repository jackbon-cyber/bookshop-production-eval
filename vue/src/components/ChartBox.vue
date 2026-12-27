<template>
  <div ref="el" class="chart-box" :style="{ height }" />
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref, watch, nextTick } from 'vue'
import * as echarts from 'echarts'

const props = defineProps({
  option: { type: Object, required: true },
  height: { type: String, default: '260px' }
})

const el = ref(null)
let chart = null

const PALETTE = ['#2f6fed', '#33c7a5', '#f0a020', '#e06b7a', '#8a7bd8', '#5aa9e6', '#c9a227']

function render() {
  if (!chart || !props.option) return
  chart.setOption({ color: PALETTE, textStyle: { fontFamily: 'inherit' }, ...props.option }, true)
}

function resize() {
  chart?.resize()
}

onMounted(async () => {
  await nextTick()
  chart = echarts.init(el.value)
  render()
  window.addEventListener('resize', resize)
})

watch(() => props.option, render, { deep: true })

onBeforeUnmount(() => {
  window.removeEventListener('resize', resize)
  chart?.dispose()
  chart = null
})

defineExpose({ resize })
</script>

<style scoped>
.chart-box {
  width: 100%;
}
</style>
