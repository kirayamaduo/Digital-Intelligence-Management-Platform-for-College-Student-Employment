export function parseAsUtc(value?: string | null): Date | null {
  if (!value) return null
  const text = String(value)
  const normalized = /[zZ]|[+-]\d{2}:?\d{2}$/.test(text) ? text : `${text}Z`
  const date = new Date(normalized)
  return Number.isNaN(date.getTime()) ? null : date
}

export function formatBeijingTime(value?: string | null, options: Intl.DateTimeFormatOptions = {}) {
  const date = parseAsUtc(value)
  if (!date) return '-'
  return date.toLocaleString('zh-CN', {
    timeZone: 'Asia/Shanghai',
    hour12: false,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    ...options,
  })
}
