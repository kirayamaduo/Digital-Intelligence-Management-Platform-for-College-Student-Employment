type StreamHandlers = {
  onDelta?: (text: string) => void
  onSources?: (data: any) => void
  onDone?: (data: any) => void
  onError?: (message: string) => void
  onEvent?: (event: string, data: any) => void
}

function parseSseBlock(block: string) {
  let event = 'message'
  const dataLines: string[] = []
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    else if (line.startsWith('data:')) dataLines.push(line.slice(5).trimStart())
  }
  const raw = dataLines.join('\n')
  let data: any = raw
  if (raw) {
    try { data = JSON.parse(raw) } catch { /* keep raw */ }
  }
  return { event, data }
}

export async function streamSse(url: string, body: any, handlers: StreamHandlers = {}) {
  const token = localStorage.getItem('access_token')
  const res = await fetch(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(body),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  if (!res.body) throw new Error('当前浏览器不支持流式读取')

  const reader = res.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    let sep = buffer.indexOf('\n\n')
    while (sep >= 0) {
      const block = buffer.slice(0, sep).trim()
      buffer = buffer.slice(sep + 2)
      if (block) {
        const { event, data } = parseSseBlock(block)
        handlers.onEvent?.(event, data)
        if (event === 'delta') handlers.onDelta?.(data?.text || '')
        else if (event === 'sources') handlers.onSources?.(data)
        else if (event === 'done') handlers.onDone?.(data)
        else if (event === 'error') handlers.onError?.(data?.message || '流式响应失败')
      }
      sep = buffer.indexOf('\n\n')
    }
  }

  const tail = buffer.trim()
  if (tail) {
    const { event, data } = parseSseBlock(tail)
    handlers.onEvent?.(event, data)
    if (event === 'delta') handlers.onDelta?.(data?.text || '')
    else if (event === 'sources') handlers.onSources?.(data)
    else if (event === 'done') handlers.onDone?.(data)
    else if (event === 'error') handlers.onError?.(data?.message || '流式响应失败')
  }
}
