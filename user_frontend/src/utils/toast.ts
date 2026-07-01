import { reactive } from 'vue'

export type ToastType = 'info' | 'success' | 'error' | 'warning'

export interface ToastItem {
  id: number
  type: ToastType
  message: string
}

interface ToastOptions {
  /** 自动消失毫秒数，0 表示不自动消失。默认 3200ms。 */
  duration?: number
  /** 去重键：相同 key 的提示在存活期内只显示一条，避免并发请求刷屏。 */
  dedupeKey?: string
}

export const toasts = reactive<ToastItem[]>([])

let seq = 0
const timers = new Map<number, ReturnType<typeof setTimeout>>()
const aliveKeys = new Set<string>()

export function dismissToast(id: number) {
  const idx = toasts.findIndex(t => t.id === id)
  if (idx >= 0) {
    const [removed] = toasts.splice(idx, 1)
    if (removed) aliveKeysDelete(removed)
  }
  const timer = timers.get(id)
  if (timer) {
    clearTimeout(timer)
    timers.delete(id)
  }
}

function aliveKeysDelete(item: ToastItem & { _key?: string }) {
  if (item._key) aliveKeys.delete(item._key)
}

function show(type: ToastType, message: string, options: ToastOptions = {}): number {
  const { duration = 3200, dedupeKey } = options
  if (dedupeKey) {
    if (aliveKeys.has(dedupeKey)) return -1
    aliveKeys.add(dedupeKey)
  }
  const id = ++seq
  const item = { id, type, message } as ToastItem & { _key?: string }
  if (dedupeKey) item._key = dedupeKey
  toasts.push(item)
  // 最多同时显示 4 条，超出移除最早的
  while (toasts.length > 4) {
    const oldest = toasts[0]
    if (oldest) dismissToast(oldest.id)
    else break
  }
  if (duration > 0) {
    timers.set(id, setTimeout(() => dismissToast(id), duration))
  }
  return id
}

export const toast = {
  info: (message: string, options?: ToastOptions) => show('info', message, options),
  success: (message: string, options?: ToastOptions) => show('success', message, options),
  warning: (message: string, options?: ToastOptions) => show('warning', message, options),
  error: (message: string, options?: ToastOptions) => show('error', message, options),
}
