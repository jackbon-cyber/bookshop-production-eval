/** 通用格式化与常量 */

export const SHELF_TEXT = { want: '想读', reading: '在读', read: '已读' }
export const SHELF_TAG = { want: 'info', reading: 'warning', read: 'success' }
export const INTENT_TEXT = {
  recommend: '图书推荐',
  search: '智能检索',
  plan: '阅读规划',
  image_search: '拍照搜书',
  profile: '画像分析',
  chat: '智能问答'
}
export const NODE_TEXT = {
  supervisor: '总调度',
  profile: '画像分析',
  retriever: '检索推荐',
  planner: '阅读规划',
  multimodal: '多模态识图',
  reviewer: '结果汇总'
}
export const NODE_LIST = ['supervisor', 'profile', 'retriever', 'planner', 'multimodal', 'reviewer']
/** 降级能力名（/agent/status 的 degrade 键），与 INTENT_TEXT 分开维护，修复 DEF-037 的表混用 */
export const CAPABILITY_TEXT = {
  route: '意图路由',
  recommend: '推荐排序',
  plan: '阅读规划',
  vision: '多模态识图',
  embedding: '向量化'
}

export const fmtDate = (value) => (value ? String(value).slice(0, 10) : '—')
export const fmtTime = (value) => (value ? String(value).replace('T', ' ').slice(0, 19) : '—')
export const fmtMs = (value) => (value >= 1000 ? `${(value / 1000).toFixed(2)}s` : `${value || 0}ms`)

export function splitTags(tags) {
  return String(tags || '')
    .split(/[,，、|]/)
    .map((t) => t.trim())
    .filter(Boolean)
}

export function pct(done, total) {
  if (!total) return 0
  return Math.min(100, Math.round((done / total) * 100))
}

/** 评分转五星数组，支持半星 */
export function stars(rating) {
  const value = Number(rating || 0)
  return Array.from({ length: 5 }, (_, i) => (value >= i + 1 ? 'full' : value >= i + 0.5 ? 'half' : 'off'))
}

export function engineTag(engine) {
  if (engine === 'llm') return { text: '大模型', type: 'success' }
  if (engine === 'vision') return { text: '视觉模型', type: 'success' }
  if (engine === 'rule') return { text: '本地规则', type: 'warning' }
  return { text: engine || '—', type: 'info' }
}
