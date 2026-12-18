import { api, expireSession } from './index.js'

export function sendMessage(sessionId, payload, signal) {
  return api.post(`/chat/sessions/${sessionId}/messages`, payload, { signal })
    .then(({ data }) => data)
}

export async function readReplyEvents(body, onEvent) {
  if (!body) throw new Error('未收到回复数据')
  const reader = body.getReader()
  const decoder = new TextDecoder()
  const separator = /\r?\n\r?\n/
  let buffer = ''
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) throw new Error('连接中断，未收到完整回复')
      buffer += decoder.decode(value, { stream: true })
      const frames = buffer.split(separator)
      buffer = frames.pop()
      for (const frame of frames) {
        const data = frame.split(/\r?\n/)
          .filter((line) => line.startsWith('data:'))
          .map((line) => line.slice(5).replace(/^ /, ''))
          .join('\n')
        if (!data) continue
        const event = JSON.parse(data)
        if (event.type === 'done') return event
        if (event.type === 'error') {
          throw Object.assign(new Error(event.message), {
            response: { status: event.status, data: { detail: event.message } },
          })
        }
        onEvent(event)
      }
    }
  } finally {
    try {
      await reader.cancel()
    } catch {
      // 连接可能已经断开。
    } finally {
      reader.releaseLock()
    }
  }
}

export async function streamMessage(sessionId, payload, onEvent, signal) {
  const token = localStorage.getItem('eh_token')
  const headers = { 'Content-Type': 'application/json', Accept: 'text/event-stream' }
  if (token) headers.Authorization = `Bearer ${token}`
  const response = await fetch(`/api/chat/sessions/${sessionId}/messages/stream`, {
    method: 'POST', headers, body: JSON.stringify(payload), signal,
  })
  if (!response.ok) {
    if (response.status === 401) expireSession(token)
    const data = await response.json().catch(() => ({}))
    throw Object.assign(new Error('发送失败'), { response: { status: response.status, data } })
  }
  return readReplyEvents(response.body, onEvent)
}
