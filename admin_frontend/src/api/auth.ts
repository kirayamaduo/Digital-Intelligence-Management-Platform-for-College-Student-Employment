import api from './index'

export const authApi = {
  login(username: string, password: string) {
    return api.post('/api/v1/auth/login', { username, password })
  },
  register(data: { username: string; email: string; password: string; nickname?: string }) {
    return api.post('/api/v1/auth/register', data)
  },
  getProfile() {
    return api.get('/api/v1/auth/me')
  },
  refreshToken(refresh_token: string) {
    return api.post('/api/v1/auth/refresh', { refresh_token })
  },
  logout() {
    return api.post('/api/v1/auth/logout')
  }
}
