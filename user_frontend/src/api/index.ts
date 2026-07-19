import axios, { type AxiosError, type InternalAxiosRequestConfig } from 'axios'
import { toast } from '../utils/toast'
import {
  clearAuthTokens,
  getAccessToken,
  getAuthRevision,
  getRefreshToken,
  saveAuthTokens,
} from '../utils/authStorage'

/** 判断是否为断网/超时等网络层错误（无 HTTP 响应），用于全站统一提示。 */
function isNetworkLevelError(error: AxiosError): boolean {
  if (axios.isCancel(error)) return false
  if (error.response) return false
  const code = error.code || ''
  if (code === 'ERR_CANCELED') return false
  if (code === 'ECONNABORTED' || code === 'ERR_NETWORK' || code === 'ETIMEDOUT') return true
  return /network error|timeout|failed to fetch/i.test(error.message || '')
}

const api = axios.create({
  baseURL: '',
  timeout: 30000,
  headers: { 'Content-Type': 'application/json' }
})

type RetryConfig = InternalAxiosRequestConfig & { _retry?: boolean }

/** 并发 401 时共用同一次 refresh，避免重复请求刷新接口。 */
let refreshing: Promise<string | null> | null = null

export function clearAuthAndRedirect() {
  clearAuthTokens()
  const base = import.meta.env.BASE_URL || '/'
  const loginPath = base.endsWith('/') ? `${base}login` : `${base}/login`
  if (!window.location.pathname.replace(/\/$/, '').endsWith('/login')) {
    window.location.href = loginPath
  }
}

function shouldAttemptRefresh(url?: string): boolean {
  if (!url) return true
  return !url.includes('/auth/login')
    && !url.includes('/auth/register')
    && !url.includes('/auth/refresh')
}

async function refreshAccessToken(): Promise<string | null> {
  const refresh_token = getRefreshToken()
  if (!refresh_token) return null
  const revision = getAuthRevision()

  try {
    // 用独立 axios 调用，避免进入本实例的 401 拦截造成递归
    const res = await axios.post('/api/v1/auth/refresh', { refresh_token }, {
      headers: { 'Content-Type': 'application/json' },
      timeout: 15000,
    })
    const body = res.data
    const data = body?.data ?? body
    const access_token = data?.access_token as string | undefined
    if (!access_token) return null
    // A logout or a different-account login that happened while this request
    // was in flight must win over the stale refresh response.
    if (getAuthRevision() !== revision || getRefreshToken() !== refresh_token) return null
    saveAuthTokens(access_token, data.refresh_token)
    return access_token
  } catch {
    return null
  }
}

function getRefreshPromise(): Promise<string | null> {
  if (!refreshing) {
    refreshing = refreshAccessToken().finally(() => {
      refreshing = null
    })
  }
  return refreshing
}

api.interceptors.request.use(config => {
  const token = getAccessToken()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

api.interceptors.response.use(
  response => response.data,
  async (error: AxiosError) => {
    const config = error.config as RetryConfig | undefined
    if (isNetworkLevelError(error)) {
      const isTimeout = error.code === 'ECONNABORTED' || /timeout/i.test(error.message || '')
      toast.error(
        isTimeout ? '请求超时，请检查网络后重试' : '网络连接中断，请检查网络后重试',
        { dedupeKey: 'net-error' },
      )
    }
    if (error.response?.status !== 401 || !config) {
      return Promise.reject(error)
    }
    if (config._retry) {
      clearAuthAndRedirect()
      return Promise.reject(error)
    }
    if (!shouldAttemptRefresh(config.url)) {
      return Promise.reject(error)
    }

    config._retry = true
    const newToken = await getRefreshPromise()
    if (!newToken) {
      clearAuthAndRedirect()
      return Promise.reject(error)
    }

    config.headers.Authorization = `Bearer ${newToken}`
    return api.request(config)
  }
)

export default api
