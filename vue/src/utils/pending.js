/**
 * 长链路请求的进行中状态（修复 DEF-032）：
 * Agent 协作 / 计划生成 / 拍照搜书普遍耗时 10~130s，原先只有一个转圈按钮，
 * 用户既看不到已耗时，也无法中途取消。这里统一提供 elapsed + abort。
 */
import { onUnmounted, ref } from 'vue'

export function usePending() {
  const busy = ref(false)
  const elapsed = ref(0)
  let timer = null
  let controller = null

  function stop() {
    busy.value = false
    if (timer) clearInterval(timer)
    timer = null
    controller = null
  }

  /** 开始一次请求，返回 axios 可用的 { signal } 配置 */
  function start() {
    controller = new AbortController()
    elapsed.value = 0
    timer = setInterval(() => { elapsed.value += 1 }, 1000)
    busy.value = true
    return { signal: controller.signal }
  }

  /** 主动取消：abort 会让拦截器 reject，调用方需自行 catch */
  function abort() {
    controller?.abort()
    stop()
  }

  onUnmounted(stop)

  return { busy, elapsed, start, stop, abort }
}
