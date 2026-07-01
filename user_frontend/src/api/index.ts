import axios, { type AxiosError, type InternalAxiosRequestConfig } from 'axios'

const api = axios.create({
  baseURL: '',
  timeout: 30000,
  headers: { 'Content-Type': 'application/json' }
})

type RetryConfig = InternalAxiosRequestConfig & { _retry?: boolean }

/** 并发 401 时共用同一次 refresh，避免重复请求刷新接口。 */
let refreshing: Promise<string | null> | null = null

export function clearAuthAndRedirect() {
  localStorage.removeItem('access_token')
  localStorage.removeItem('refresh_token')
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
  const refresh_token = localStorage.getItem('refresh_token')
  if (!refresh_token) return null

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
    localStorage.setItem('access_token', access_token)
    if (data.refresh_token) {
      localStorage.setItem('refresh_token', data.refresh_token)
    }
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
  const token = localStorage.getItem('access_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

api.interceptors.response.use(
  response => response.data,
  async (error: AxiosError) => {
    const config = error.config as RetryConfig | undefined
    if (error.response?.status !== 401 || !config || config._retry) {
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
