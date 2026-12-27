/**
 * axios 封装：自动带 token（Header `token`）+ 统一响应体解包
 * 后端约定：{"code":"200","msg":"请求成功","data":...}，异常同样返回 HTTP 200，靠 code 判断
 */
import axios from 'axios'
import { ElMessage } from 'element-plus'
import { getToken, clearAuth, visitorId } from './auth'

export const BASE_URL = (import.meta.env.VITE_BASE_URL || 'http://127.0.0.1:9090').replace(/\/$/, '')

const service = axios.create({ baseURL: BASE_URL, timeout: 180000 })

service.interceptors.request.use((config) => {
  const token = getToken()
  if (token) config.headers.token = token
  // 安全修复 DEF-003：游客会话隔离键，后端据此区分不同访客的会话
  config.headers['X-Visitor-Id'] = visitorId()
  return config
})

service.interceptors.response.use(
  (response) => {
    const body = response.data
    // 二进制下载等非统一响应体透传
    if (response.config.responseType && response.config.responseType !== 'json') return body ?? response
    if (!(body && typeof body === 'object') || body.code === undefined) {
      // 修复 DEF-026：缺少 code 字段不再“当成数据返回”，否则前端会拿着 404/HTML 体继续跑
      const msg = `接口响应格式异常（HTTP ${response.status}：${response.config.url}）`
      ElMessage.error(msg)
      return Promise.reject(new Error(msg))
    }
    if (String(body.code) === '200') return body.data
    if (String(body.code) === '401') {
      clearAuth()
      ElMessage.error(body.msg || '登录已失效，请重新登录')
      import('@/router').then(({ default: router }) => {
        if (router.currentRoute.value.path !== '/login') router.replace('/login')
      })
      return Promise.reject(new Error(body.msg || '未登录'))
    }
    ElMessage.error(body.msg || '请求失败')
    return Promise.reject(new Error(body.msg || '请求失败'))
  },
  (error) => {
    // 主动取消（DEF-032 的“取消”按钮）不该弹错误提示
    if (axios.isCancel(error) || error?.code === 'ERR_CANCELED') return Promise.reject(error)
    if (error?.response && !error.response.data?.code) {
      // 修复 DEF-026：非统一响应体（网关 HTML、真 4xx/5xx）也要显式报错
      const msg = `请求失败（HTTP ${error.response.status}：${error.config?.url}）`
      ElMessage.error(msg)
      return Promise.reject(new Error(msg))
    }
    const msg = error?.code === 'ECONNABORTED' ? '请求超时，请重试' : error?.message || '网络异常'
    ElMessage.error(`${msg}（后端 ${BASE_URL} 是否已启动？）`)
    return Promise.reject(error)
  }
)

/** 把后端返回的相对路径（files/cover/1）拼成可访问外链 */
export function fullUrl(path) {
  if (!path) return ''
  if (/^https?:\/\//i.test(path)) return path
  return BASE_URL + (path.startsWith('/') ? path : '/' + path)
}

export default service
