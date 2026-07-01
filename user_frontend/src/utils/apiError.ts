import type { AxiosError } from 'axios'

const FIELD_LABELS: Record<string, string> = {
  email: '邮箱',
  username: '用户名',
  password: '密码',
  new_password: '新密码',
  code: '验证码',
  nickname: '昵称',
}

/** 比简单正则更严：拒绝连续点号等常见无效邮箱 */
export function isValidEmail(email: string): boolean {
  const e = email.trim()
  if (!e || e.length > 254) return false
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(e)) return false
  const [local, domain] = e.split('@')
  if (!local || !domain) return false
  if (local.startsWith('.') || local.endsWith('.') || local.includes('..')) return false
  if (domain.startsWith('.') || domain.endsWith('.') || domain.includes('..')) return false
  return true
}

export function parseApiError(err: unknown, fallback = '操作失败，请稍后重试'): string {
  if (!err || typeof err !== 'object') return fallback
  const ax = err as AxiosError<{ message?: string; detail?: unknown }>
  const data = ax.response?.data

  if (data?.message && typeof data.message === 'string') return data.message

  const detail = data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length) {
    return detail.map((item: { loc?: unknown[]; msg?: string }) => {
      const loc = Array.isArray(item.loc)
        ? item.loc.filter((x): x is string => typeof x === 'string' && x !== 'body')
        : []
      const field = loc[loc.length - 1] || ''
      const label = FIELD_LABELS[field] || field
      const msg = item.msg || '格式不正确'
      return label ? `${label}格式不正确` : msg
    }).join('；')
  }

  if (ax.response?.status === 422) return '请检查表单填写是否正确'
  if (ax.message && !/^Request failed with status code \d+$/.test(ax.message)) {
    return ax.message
  }
  return fallback
}
