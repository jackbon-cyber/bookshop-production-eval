/**
 * 接口集中封装：按后端 api/ 的 14 个路由模块分组
 * 路径与 settings 保持一致，返回值已由 request.js 解包为 data 本体
 */
import service from '@/utils/request'

// 会跑完整 Agent 协作的接口（多节点 + 推理型大模型）单列放宽超时，默认 180s 容易撞线
const AGENT_TIMEOUT = 300000

/* ---------------- 认证 ---------------- */
export const authApi = {
  login: (data) => service.post('/login', data),
  register: (data) => service.post('/register', data),
  updatePassword: (data) => service.put('/updatePassword', data)
}

/* ---------------- 用户 / 画像 / 记忆 ---------------- */
export const userApi = {
  info: () => service.get('/user/info'),
  profile: () => service.get('/user/profile'),
  stat: () => service.get('/user/stat'),
  memory: (limit = 30) => service.get('/user/memory', { params: { limit } }),
  forget: (id) => service.delete(`/user/memory/${id}`),
  password: (data) => service.put('/user/password', data),
  page: (params) => service.get('/user/selectPage', { params }),
  add: (data) => service.post('/user/add', data),
  update: (data) => service.put('/user/update', data),
  status: (id, status) => service.put(`/user/status/${id}`, null, { params: { status } }),
  remove: (id) => service.delete(`/user/delete/${id}`),
  removeBatch: (ids) => service.delete('/user/deleteBatch', { data: { ids } }),
  // 管理员账号
  adminPage: (params) => service.get('/user/admin/selectPage', { params }),
  adminAdd: (data) => service.post('/user/admin/add', data),
  adminUpdate: (data) => service.put('/user/admin/update', data),
  adminRemove: (id) => service.delete(`/user/admin/delete/${id}`)
}

/* ---------------- 图书 ---------------- */
export const bookApi = {
  page: (params) => service.get('/book/selectPage', { params }),
  hot: (limit = 8) => service.get('/book/hot', { params: { limit } }),
  categories: () => service.get('/book/categories'),
  detail: (id) => service.get(`/book/selectById/${id}`),
  add: (data) => service.post('/book/add', data),
  update: (data) => service.put('/book/update', data),
  remove: (id) => service.delete(`/book/delete/${id}`),
  reindex: () => service.post('/book/reindex'),
  vectorStats: () => service.get('/book/vector/stats'),
  fetchCover: (id) => service.post(`/book/cover/fetch/${id}`),
  fetchAllCover: (limit = 50, sync = 0) => service.post('/book/cover/fetchAll', null, { params: { limit, sync } }),
  coverStatus: () => service.get('/book/cover/status')
}

/* ---------------- 书架 ---------------- */
export const shelfApi = {
  save: (data) => service.post('/shelf/save', data),
  list: (params) => service.get('/shelf/list', { params }),
  remove: (id) => service.delete(`/shelf/delete/${id}`)
}

/* ---------------- 推荐 ---------------- */
export const recommendApi = {
  ask: (data, config = {}) => service.post('/recommend/ask', data, { timeout: AGENT_TIMEOUT, ...config }),
  personal: (limit = 6) => service.get('/recommend/personal', { params: { limit } })
}

/* ---------------- 阅读计划 ---------------- */
export const planApi = {
  generate: (data, config = {}) => service.post('/plan/generate', data, { timeout: AGENT_TIMEOUT, ...config }),
  list: (params) => service.get('/plan/list', { params }),
  detail: (id) => service.get(`/plan/detail/${id}`),
  checkin: (taskId, checked) => service.put(`/plan/checkin/${taskId}`, { checked }),
  remove: (id) => service.delete(`/plan/delete/${id}`)
}

/* ---------------- 对话 ---------------- */
export const chatApi = {
  ask: (data, config = {}) => service.post('/chat/ask', data, { timeout: AGENT_TIMEOUT, ...config }),
  history: (params) => service.get('/chat/history', { params }),
  sessions: (limit = 20) => service.get('/chat/sessions', { params: { limit } }),
  clear: (sessionId = '') => service.delete('/chat/clear', { params: { sessionId } }),
  trend: (days = 7) => service.get('/chat/trend', { params: { days } })
}

/* ---------------- 多模态 ---------------- */
export const visionApi = {
  upload: (form, config = {}) => service.post('/multimodal/upload', form, { timeout: AGENT_TIMEOUT, ...config }),
  recognize: (image, config = {}) => service.post('/multimodal/recognize', { image }, { timeout: AGENT_TIMEOUT, ...config }),
  search: (form, config = {}) => service.post('/multimodal/search', form, { timeout: AGENT_TIMEOUT, ...config })
}

/* ---------------- 公告 ---------------- */
export const noticeApi = {
  types: () => service.get('/notice/types'),
  all: (limit = 10) => service.get('/notice/selectAll', { params: { limit } }),
  page: (params) => service.get('/notice/selectPage', { params }),
  detail: (id) => service.get(`/notice/detail/${id}`),
  add: (data) => service.post('/notice/add', data),
  update: (data) => service.put('/notice/update', data),
  remove: (id) => service.delete(`/notice/delete/${id}`),
  removeBatch: (ids) => service.delete('/notice/delete/batch', { data: { ids } })
}

/* ---------------- 文件 ---------------- */
export const fileApi = {
  upload: (form) => service.post('/files/upload', form),
  dirs: () => service.get('/files/dirs')
}

/* ---------------- AI 运维 ---------------- */
export const agentApi = {
  status: () => service.get('/agent/status'),
  logs: (params) => service.get('/agent/logs', { params }),
  logDetail: (runId) => service.get('/agent/logs/all', { params: { runId } }),
  stats: (days = 7) => service.get('/agent/stats', { params: { days } })
}

/* ---------------- 模型配置 ---------------- */
export const llmApi = {
  config: () => service.get('/llm/config'),
  save: (data) => service.post('/llm/config', data),
  test: (data) => service.post('/llm/test', data || {}),
  reload: () => service.post('/llm/reload'),
  status: () => service.get('/llm/status')
}

/* ---------------- Prompt ---------------- */
export const promptApi = {
  list: () => service.get('/prompt/list'),
  save: (data) => service.post('/prompt/save', data),
  toggle: (id, enabled) => service.put('/prompt/toggle', { id, enabled }),
  defaults: () => service.get('/prompt/defaults')
}

/* ---------------- 大屏 ---------------- */
export const dashboardApi = {
  overview: () => service.get('/dashboard/overview')
}
