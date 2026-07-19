import { defineStore } from 'pinia'
import { ref } from 'vue'
import { authApi } from '../api/auth'
import { clearAuthAndRedirect } from '../api/index'
import { getAccessToken, saveAuthTokens } from '../utils/authStorage'

export const useAuthStore = defineStore('auth', () => {
  const user = ref<any>(null)
  const isLoggedIn = ref(false)

  function _saveTokens(data: any) {
    saveAuthTokens(data.access_token, data.refresh_token)
    isLoggedIn.value = true
  }

  async function login(username: string, password: string) {
    const res: any = await authApi.login(username, password)
    if (res.code !== 200) throw new Error(res.message || '登录失败')
    _saveTokens(res.data)
    await fetchProfile()
    return res.data
  }

  async function register(data: { username: string; email: string; password: string; nickname?: string; code: string }) {
    const res: any = await authApi.register(data)
    if (res.code !== 200) throw new Error(res.message || '注册失败')
    _saveTokens(res.data)
    await fetchProfile()
    return res.data
  }

  async function fetchProfile() {
    try {
      const res: any = await authApi.getProfile()
      user.value = res.data
    } catch {
      // access 过期时拦截器会自动 refresh 并重试；refresh 也失败才会跳转登录。
      // 网络抖动等临时错误不应清 token。
    }
  }

  async function logout() {
    try {
      await authApi.logout()
    } catch {
      // Local logout must still complete when the server/session is unavailable.
    } finally {
      user.value = null
      isLoggedIn.value = false
      clearAuthAndRedirect()
    }
  }

  function checkAuth() {
    const token = getAccessToken()
    if (token) {
      isLoggedIn.value = true
      fetchProfile()
    }
  }

  return { user, isLoggedIn, login, register, fetchProfile, logout, checkAuth }
})
