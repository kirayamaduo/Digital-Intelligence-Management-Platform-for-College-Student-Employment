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
  getProfile() {
    return api.get('/api/v1/auth/me')
  },
  getPersona() {
    return api.get('/api/v1/auth/me/persona')
  },
  updateProfile(data: Record<string, any>) {
    return api.put('/api/v1/auth/me', data)
  },
  refreshToken(refresh_token: string) {
    return api.post('/api/v1/auth/refresh', { refresh_token })
  }
}
