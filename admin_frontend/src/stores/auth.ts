import { defineStore } from 'pinia'
import { ref } from 'vue'
import { authApi } from '../api/auth'
import type { ApiResponse } from '../types'

export const useAuthStore = defineStore('auth', () => {
  const user = ref<any>(null)
  const isLoggedIn = ref(false)
  const isAdmin = ref(false)

  async function login(username: string, password: string) {
    const res: any = await authApi.login(username, password)
    const data = res.data
    localStorage.setItem('access_token', data.access_token)
    localStorage.setItem('refresh_token', data.refresh_token)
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
    } catch {
      logout()
    }
  }

  function logout() {
    localStorage.removeItem('access_token')
    localStorage.removeItem('refresh_token')
    user.value = null
    isLoggedIn.value = false
    isAdmin.value = false
    window.location.href = '/#/login'
  }

  function checkAuth() {
    const token = localStorage.getItem('access_token')
    if (token) {
      isLoggedIn.value = true
      fetchProfile()
    }
  }

  return { user, isLoggedIn, isAdmin, login, logout, fetchProfile, checkAuth }
})
