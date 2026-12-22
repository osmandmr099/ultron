import type { ChatEvent, CodeIntent, Mode } from './types'

declare global {
  interface Window {
    ultron: {
      connection: () => Promise<{ port: number; token: string }>
      setTheme: (theme: string) => void
      notify: (title: string, body: string) => void
      chooseFolder: () => Promise<string | null>
      configure: (values: { shortcut: string; tray: boolean; language: 'en' | 'tr' }) => Promise<boolean>
      onFolder: (listener: (path: string) => void) => () => void
      onVoice: (listener: (active: boolean) => void) => () => void
      closeVoice: () => void
      showConversation: (id: number | null) => void
      onConversation: (listener: (id: number | null) => void) => () => void
    }
  }
}

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const { port, token } = await window.ultron.connection()
  const headers = new Headers(init.headers)
  headers.set('X-Ultron-Token', token)
  if (typeof init.body === 'string') headers.set('Content-Type', 'application/json')
  const response = await fetch(`http://127.0.0.1:${port}${path}`, { ...init, headers })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(typeof body?.detail === 'string' ? body.detail : `Request failed (${response.status})`)
  }
  return response
}

async function json<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await request(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })
  return response.json()
}

export const api = {
  get: <T>(path: string) => json<T>(path),
  post: <T>(path: string, body?: unknown) => json<T>(path, 'POST', body),
  put: <T>(path: string, body: unknown) => json<T>(path, 'PUT', body),
  remove: <T = { deleted: number }>(path: string) => json<T>(path, 'DELETE'),

  async audio(path: string, body: unknown): Promise<ArrayBuffer> {
    const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
    return response.arrayBuffer()
  },

  async transcribe(audio: Blob): Promise<string> {
    const form = new FormData()
    form.append('audio', audio, 'recording.webm')
    const response = await request('/transcribe', { method: 'POST', body: form })
    return (await response.json()).text
  },

  chat: (
    body: { message: string; conversation_id: number | null; mode: Mode; intent: CodeIntent | null; voice: boolean },
    signal: AbortSignal
  ) => api.stream<ChatEvent>('/chat', body, signal),

  async *stream<T>(path: string, body: unknown, signal: AbortSignal): AsyncGenerator<T> {
    const response = await request(path, { method: 'POST', body: JSON.stringify(body), signal })
    const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader()
    let buffer = ''
    while (true) {
      const { done, value } = await reader.read()
      if (done) return
      buffer += value
      const lines = buffer.split('\n')
      buffer = lines.pop() ?? ''
      for (const line of lines) if (line) yield JSON.parse(line)
    }
  }
}
