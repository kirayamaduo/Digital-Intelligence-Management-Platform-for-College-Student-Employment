import { getAccessToken } from './authStorage'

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
  const token = getAccessToken()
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

  // 已收到 done/error 事件；已收到任意内容。用于区分「正常结束后连接关闭」与「真正的早期失败」。
  let finished = false
  let received = false

  const dispatch = (block: string) => {
    const { event, data } = parseSseBlock(block)
    handlers.onEvent?.(event, data)
    if (event === 'delta') { received = true; handlers.onDelta?.(data?.text || '') }
    else if (event === 'sources') handlers.onSources?.(data)
    else if (event === 'done') { finished = true; handlers.onDone?.(data) }
    else if (event === 'error') { finished = true; handlers.onError?.(data?.message || '流式响应失败') }
  }

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      let sep = buffer.indexOf('\n\n')
      while (sep >= 0) {
        const block = buffer.slice(0, sep).trim()
        buffer = buffer.slice(sep + 2)
        if (block) dispatch(block)
        sep = buffer.indexOf('\n\n')
      }
    }

    const tail = buffer.trim()
    if (tail) dispatch(tail)
  } catch (err) {
    // 流内容已正常产出、或已收到结束事件后，部分浏览器（如 Safari）在服务端关闭连接时
    // 会让 reader.read() 抛出 "Load failed" / "network error"。此时不应作为错误上报。
    if (!finished && !received) throw err
  }
}
