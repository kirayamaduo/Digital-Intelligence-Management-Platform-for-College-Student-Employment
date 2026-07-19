import axios, { type AxiosError, type InternalAxiosRequestConfig } from 'axios'
import {
  clearAuthTokens,
  getAccessToken,
  getAuthRevision,
  getRefreshToken,
  saveAuthTokens,
} from '../utils/authStorage'

const api = axios.create({
  baseURL: '',
  timeout: 30000,
  headers: { 'Content-Type': 'application/json' }
})

type RetryConfig = InternalAxiosRequestConfig & { _retry?: boolean }
let refreshing: Promise<string | null> | null = null

function redirectToLogin() {
  clearAuthTokens()
  const loginPath = `${import.meta.env.BASE_URL}login`
  if (!window.location.pathname.replace(/\/$/, '').endsWith('/login')) {
    window.location.href = loginPath
  }
}

function shouldAttemptRefresh(url?: string) {
  if (!url) return false
  return !url.includes('/auth/login') && !url.includes('/auth/refresh')
}

async function refreshAccessToken(): Promise<string | null> {
  const refresh_token = getRefreshToken()
  if (!refresh_token) return null
  const revision = getAuthRevision()
  try {
    const response = await axios.post('/api/v1/auth/refresh', { refresh_token }, {
      headers: { 'Content-Type': 'application/json' },
      timeout: 15000,
    })
    const body = response.data
    const data = body?.data ?? body
    const accessToken = data?.access_token as string | undefined
    if (!accessToken) return null
    if (getAuthRevision() !== revision || getRefreshToken() !== refresh_token) return null
    saveAuthTokens(accessToken, data.refresh_token)
    return accessToken
  } catch {
    return null
  }
}

function getRefreshPromise() {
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
    if (error.response?.status !== 401 || !config) {
      return Promise.reject(error)
    }
    if (config._retry) {
      redirectToLogin()
      return Promise.reject(error)
    }
    if (!shouldAttemptRefresh(config.url)) {
      return Promise.reject(error)
    }

    config._retry = true
    const newToken = await getRefreshPromise()
    if (!newToken) {
      redirectToLogin()
      return Promise.reject(error)
    }

    config.headers.Authorization = `Bearer ${newToken}`
    return api.request(config)
  }
)

export default api
