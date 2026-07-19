import api from './index'

export const authApi = {
  login(username: string, password: string) {
    return api.post('/api/v1/auth/login', { username, password })
  },
  register(data: { username: string; email: string; password: string; nickname?: string; code: string }) {
    return api.post('/api/v1/auth/register', data)
  },
  sendEmailCode(email: string) {
    return api.post('/api/v1/auth/send-email-code', { email })
  },
  sendResetCode(email: string) {
    return api.post('/api/v1/auth/send-reset-code', { email })
  },
  resetPassword(data: { email: string; code: string; new_password: string }) {
    return api.post('/api/v1/auth/reset-password', data)
  },
  getProfile() {
    return api.get('/api/v1/auth/me')
  },
  getPersona() {
    return api.get('/api/v1/auth/me/persona')
  },
  updateProfile(data: Record<string, any>) {
    return api.put('/api/v1/auth/me', data)
  },
  uploadAvatar(file: File) {
    const form = new FormData()
    form.append('file', file)
    return api.post('/api/v1/auth/me/avatar', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
  refreshToken(refresh_token: string) {
    return api.post('/api/v1/auth/refresh', { refresh_token })
  },
  logout() {
    return api.post('/api/v1/auth/logout')
  },
  // 我的 AI 画像（仅本人）
  getMyPersona() {
    return api.get('/api/v1/auth/me/persona')
  },
  // 账户安全
  changePassword(data: { old_password: string; new_password: string }) {
    return api.post('/api/v1/auth/me/change-password', data)
  },
  sendEmailChangeCode(email: string) {
    return api.post('/api/v1/auth/me/send-email-change-code', { email })
  },
  changeEmail(data: { email: string; code: string }) {
    return api.post('/api/v1/auth/me/change-email', data)
  },
  getLoginLogs() {
    return api.get('/api/v1/auth/me/login-logs')
  },
  // 隐私与数据
  getDataSnapshot(masked = true) {
    return api.get('/api/v1/auth/me/data-snapshot', { params: { masked } })
  },
  erasePersona() {
    return api.delete('/api/v1/auth/me/persona')
  },
  updatePersonaTags(tags: string[]) {
    return api.put('/api/v1/auth/me/persona/tags', { tags })
  },
  requestErasure(reason: string) {
    return api.post('/api/v1/auth/me/erasure-request', { reason })
  },
}
