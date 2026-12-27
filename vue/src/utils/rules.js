/**
 * 表单校验规则集中处（修复 DEF-017：前端几乎零校验，全靠后端 toast 兜底）
 * 阈值优先从后端 GET /settings 同步，拿不到时退化为与 settings.py 一致的默认值，
 * 避免「placeholder 写了至少 6 位但提交不拦」这类前后端口径分裂。
 */
import { reactive } from 'vue'
import service from './request'

export const LIMITS = reactive({
  minUsername: 3,
  minPassword: 6,
  maxPassword: 64,
  planMaxDays: 60,
  maxImageMb: 8,
  loaded: false
})

let loading = null

/** 幂等：全局只拉一次，失败后允许下次进入页面重试 */
export function loadLimits() {
  if (loading) return loading
  loading = service
    .get('/settings')
    .then((d) => {
      if (!d || typeof d !== 'object') return LIMITS
      if (d.minUsernameLen) LIMITS.minUsername = d.minUsernameLen
      if (d.minPasswordLen) LIMITS.minPassword = d.minPasswordLen
      if (d.planMaxDays) LIMITS.planMaxDays = d.planMaxDays
      if (d.maxImageMb) LIMITS.maxImageMb = d.maxImageMb
      LIMITS.loaded = true
      return LIMITS
    })
    .catch(() => {
      loading = null
      return LIMITS
    })
  return loading
}

const fail = (callback, message) => callback(new Error(message))

/** 账号：长度取后端策略，同时拦住全空白 */
export function usernameRule(label = '账号') {
  return {
    required: true,
    validator: (rule, value, callback) => {
      const text = String(value ?? '').trim()
      if (!text) return fail(callback, `请填写${label}`)
      if (text.length < LIMITS.minUsername) return fail(callback, `${label}至少 ${LIMITS.minUsername} 位`)
      if (text.length > 64) return fail(callback, `${label}不能超过 64 位`)
      callback()
    },
    trigger: 'blur'
  }
}

/** 口令：allowEmpty 用于「编辑时留空表示不改」 */
export function passwordRule(label = '密码', { allowEmpty = false } = {}) {
  return {
    required: !allowEmpty,
    validator: (rule, value, callback) => {
      if (!value) return allowEmpty ? callback() : fail(callback, `请填写${label}`)
      if (String(value).length < LIMITS.minPassword) {
        return fail(callback, `${label}至少 ${LIMITS.minPassword} 位`)
      }
      if (String(value).length > LIMITS.maxPassword) {
        return fail(callback, `${label}不能超过 ${LIMITS.maxPassword} 位`)
      }
      callback()
    },
    trigger: 'blur'
  }
}

/**
 * 登录用的口令规则：只拦“没填”和“过长”，不校强度。
 * 回归修正：把注册策略套到登录表单上，会让存量短口令账号（如种子管理员 admin）永久进不去。
 */
export function loginPasswordRule(label = '密码') {
  return {
    required: true,
    validator: (rule, value, callback) => {
      if (!value) return fail(callback, `请填写${label}`)
      if (String(value).length > LIMITS.maxPassword) {
        return fail(callback, `${label}不能超过 ${LIMITS.maxPassword} 位`)
      }
      callback()
    },
    trigger: 'blur'
  }
}

export function textRule(label = '内容', { max = 120, min = 1, required = true } = {}) {
  return {
    required,
    validator: (rule, value, callback) => {
      const text = String(value ?? '').trim()
      if (!text) return required ? fail(callback, `请填写${label}`) : callback()
      if (text.length < min) return fail(callback, `${label}至少 ${min} 个字符`)
      if (text.length > max) return fail(callback, `${label}不能超过 ${max} 个字符`)
      callback()
    },
    trigger: ['blur', 'change']
  }
}

export function numberRule(label = '数值', { min = 0, max = Number.MAX_SAFE_INTEGER, integer = false, required = true } = {}) {
  return {
    required,
    validator: (rule, value, callback) => {
      if (value === '' || value === null || value === undefined) {
        return required ? fail(callback, `请填写${label}`) : callback()
      }
      const num = Number(value)
      if (Number.isNaN(num)) return fail(callback, `${label}必须是数字`)
      if (integer && !Number.isInteger(num)) return fail(callback, `${label}必须是整数`)
      if (num < min || num > max) return fail(callback, `${label}需在 ${min}~${max} 之间`)
      callback()
    },
    trigger: ['blur', 'change']
  }
}

export function phoneRule(label = '手机号') {
  return {
    validator: (rule, value, callback) => {
      const text = String(value ?? '').trim()
      if (!text) return callback()
      if (!/^1[3-9]\d{9}$/.test(text)) return fail(callback, `${label}格式不正确`)
      callback()
    },
    trigger: 'blur'
  }
}

export function urlRule(label = '链接') {
  return {
    validator: (rule, value, callback) => {
      const text = String(value ?? '').trim()
      if (!text) return callback()
      if (!/^https?:\/\/\S+$/i.test(text)) return fail(callback, `${label}需以 http(s):// 开头`)
      callback()
    },
    trigger: 'blur'
  }
}
