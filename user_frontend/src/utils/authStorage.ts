export const ACCESS_TOKEN_KEY = 'user_access_token'
export const REFRESH_TOKEN_KEY = 'user_refresh_token'
let authRevision = 0

export function getAuthRevision(): number {
  return authRevision
}

export function getAccessToken(): string | null {
  return localStorage.getItem(ACCESS_TOKEN_KEY)
}

export function getRefreshToken(): string | null {
  return localStorage.getItem(REFRESH_TOKEN_KEY)
}

export function saveAuthTokens(accessToken: string, refreshToken?: string): void {
  authRevision += 1
  localStorage.setItem(ACCESS_TOKEN_KEY, accessToken)
  if (refreshToken) localStorage.setItem(REFRESH_TOKEN_KEY, refreshToken)
}

export function clearAuthTokens(): void {
  authRevision += 1
  localStorage.removeItem(ACCESS_TOKEN_KEY)
  localStorage.removeItem(REFRESH_TOKEN_KEY)
}

export function clearLegacyAuthArtifacts(): void {
  localStorage.removeItem('access_token')
  localStorage.removeItem('refresh_token')

  // Never consume the retired cross-port handoff. Only scrub credentials from
  // an old bookmarked/history URL so they cannot remain visible or be copied.
  if (typeof window === 'undefined' || !window.location.hash) return
  const fragment = new URLSearchParams(window.location.hash.slice(1))
  if (!fragment.has('__tk') && !fragment.has('__rt')) return
  fragment.delete('__tk')
  fragment.delete('__rt')
  const safeHash = fragment.toString()
  window.history.replaceState(
    window.history.state,
    '',
    `${window.location.pathname}${window.location.search}${safeHash ? `#${safeHash}` : ''}`,
  )
}
