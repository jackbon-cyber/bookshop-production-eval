/**
 * 登录态与引擎状态（纯本地存储，不依赖 axios，避免与 request.js 循环引用）
 * token 通过 Header `token` 携带；后端按 token 解析出当前用户（游客为空）
 */
import { reactive } from 'vue'

const KEY_TOKEN = 'bs_token'
const KEY_USER = 'bs_user'
const KEY_VISITOR = 'bs_visitor'

export const auth = reactive({
  token: localStorage.getItem(KEY_TOKEN) || '',
  user: JSON.parse(localStorage.getItem(KEY_USER) || 'null'),
  // 当前推理引擎：llm = 大模型 + 本地兜底，rule = 本地规则引擎（离线可用）
  llmEnabled: false,
  chatModel: '',
  ready: false
})

export function getToken() {
  return auth.token
}

export function setLogin(payload = {}) {
  auth.token = payload.token || ''
  auth.user = payload.user || null
  if (auth.token) localStorage.setItem(KEY_TOKEN, auth.token)
  if (auth.user) localStorage.setItem(KEY_USER, JSON.stringify(auth.user))
}

export function patchUser(fields = {}) {
  auth.user = { ...(auth.user || {}), ...fields }
  localStorage.setItem(KEY_USER, JSON.stringify(auth.user))
}

export function clearAuth() {
  auth.token = ''
  auth.user = null
  localStorage.removeItem(KEY_TOKEN)
  localStorage.removeItem(KEY_USER)
}

export function setEngine(payload = {}) {
  auth.llmEnabled = !!payload.llmEnabled
  auth.chatModel = payload.chatModel || ''
  auth.ready = true
}

export const role = () => auth.user?.role || ''
export const isAdmin = () => role() === 'admin'
export const isReader = () => role() === 'reader'
export const displayName = () => auth.user?.nickname || auth.user?.username || '游客'

/**
 * 游客隔离键（安全修复 DEF-003）：同一浏览器共用一个随机 id，
 * 后端据此把不同访客的会话分进不同的 bucket，不再全栈共用 userId=0/default。
 */
export function visitorId() {
  let id = localStorage.getItem(KEY_VISITOR) || ''
  if (!/^[A-Za-z0-9_-]{8,64}$/.test(id)) {
    id = (crypto.randomUUID?.() || `v${Date.now()}${Math.random().toString(36).slice(2, 10)}`).replace(/-/g, '')
    localStorage.setItem(KEY_VISITOR, id)
  }
  return id
}
