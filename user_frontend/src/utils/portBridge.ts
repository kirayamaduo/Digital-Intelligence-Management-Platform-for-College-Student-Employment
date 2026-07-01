// 双端口（HTTP 9178 / 自签 HTTPS 9443）之间的登录态交接。
// 背景：模拟面试需要摄像头/麦克风，浏览器要求安全上下文 → 必须用 HTTPS(9443)。
// 而 http://host:9178 与 https://host:9443 属于不同 origin，localStorage 互相隔离，
// 直接跨端口跳转会丢失登录态。这里在跳转时把 token 放进 URL hash 交接，落地后立刻消费并清理。

export const HTTP_PORT = '9178'
export const HTTPS_PORT = '9443'

function isLocalHost(): boolean {
  return location.hostname === 'localhost' || location.hostname === '127.0.0.1'
}

export function isOnHttps9443(): boolean {
  return !isLocalHost() && location.protocol === 'https:' && location.port === HTTPS_PORT
}

/** 跨端口跳转，并把当前登录 token 通过 URL hash 交接给目标端口。 */
export function crossPortRedirect(targetProtocol: 'http:' | 'https:', targetPort: string, fullPath: string): void {
  const at = localStorage.getItem('access_token') || ''
  const rt = localStorage.getItem('refresh_token') || ''
  const path = fullPath.startsWith('/') ? fullPath : `/${fullPath}`
  let url = `${targetProtocol}//${location.hostname}:${targetPort}${path}`
  if (at) {
    const handoff = `__tk=${encodeURIComponent(at)}&__rt=${encodeURIComponent(rt)}`
    url += (url.includes('#') ? '&' : '#') + handoff
  }
  location.replace(url)
}

/** 应用启动时调用：消费 URL hash 中的 token 交接信息并清理地址栏。 */
export function consumeTokenHandoff(): void {
  if (typeof window === 'undefined' || !location.hash) return
  const params = new URLSearchParams(location.hash.replace(/^#/, ''))
  const at = params.get('__tk')
  if (!at) return
  localStorage.setItem('access_token', at)
  const rt = params.get('__rt')
  if (rt) localStorage.setItem('refresh_token', rt)
  params.delete('__tk')
  params.delete('__rt')
  const rest = params.toString()
  const clean = location.pathname + location.search + (rest ? `#${rest}` : '')
  history.replaceState(null, '', clean)
}
