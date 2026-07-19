import { defineStore } from 'pinia'
import { ref } from 'vue'
import { authApi } from '../api/auth'
import { clearAuthTokens, getAccessToken, saveAuthTokens } from '../utils/authStorage'

export const useAuthStore = defineStore('auth', () => {
  const user = ref<any>(null)
  const isLoggedIn = ref(false)
  const isAdmin = ref(false)

  async function login(username: string, password: string) {
    const res: any = await authApi.login(username, password)
    const data = res.data
    if (data.role !== 'admin') {
      clearAuth()
      throw new Error('管理端仅限管理员账号登录，请使用学生端访问普通用户功能')
    }
    saveAuthTokens(data.access_token, data.refresh_token)
    isLoggedIn.value = true
    isAdmin.value = data.role === 'admin'
    await fetchProfile()
    return data
  }

  async function fetchProfile() {
    try {
      const res: any = await authApi.getProfile()
      user.value = res.data
      isAdmin.value = res.data?.role === 'admin'
      if (!isAdmin.value) logout()
    } catch (error: any) {
      // A transient network/5xx failure must not destroy a valid admin session.
      // The API interceptor already attempts refresh for 401 responses.
      const status = error?.response?.status
      if (status === 401 || status === 403) logout()
    }
  }

  function clearAuth() {
    clearAuthTokens()
    user.value = null
    isLoggedIn.value = false
    isAdmin.value = false
  }

  async function logout() {
    try {
      await authApi.logout()
    } catch {
      // Local logout must still complete when the server/session is unavailable.
    } finally {
      clearAuth()
      window.location.href = `${import.meta.env.BASE_URL}login`
    }
  }

  function checkAuth() {
    const token = getAccessToken()
    if (token) {
      isLoggedIn.value = true
      fetchProfile()
    }
  }

  return { user, isLoggedIn, isAdmin, login, logout, fetchProfile, checkAuth, clearAuth }
})
