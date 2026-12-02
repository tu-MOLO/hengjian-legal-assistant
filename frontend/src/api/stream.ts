import type { ReviewPayload } from './index'
import type { ConsultationStreamEvent, ReviewStreamEvent } from '../types'

const API_BASE = '/api'

async function readErrorDetail(response: Response): Promise<string> {
  try {
    const body = await response.json()
    const detail = (body as { detail?: unknown })?.detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail) && detail.length) {
      const messages = detail
        .map((item: { msg?: string }) => item?.msg)
        .filter((msg): msg is string => Boolean(msg))
      if (messages.length) return messages.join('；')
    }
    if (detail && typeof detail === 'object') {
      const message = (detail as { message?: unknown }).message
      if (typeof message === 'string') return message
      return JSON.stringify(detail)
    }
  } catch {
    // 响应体不是 JSON：退回到 HTTP 状态描述
  }
  return `请求失败（HTTP ${response.status}）`
}

function handleBlock<TEvent>(block: string, onEvent: (event: TEvent) => void) {
  const dataLines: string[] = []
  for (const rawLine of block.split('\n')) {
    const line = rawLine.trimEnd()
    if (!line.startsWith('data:')) continue
    dataLines.push(line.slice(5).trimStart())
  }
  const payload = dataLines.join('\n').trim()
  if (!payload) return
  onEvent(JSON.parse(payload) as TEvent)
}

async function readEventStream<TEvent>(
  url: string,
  payload: unknown,
  onEvent: (event: TEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  })

  if (!response.ok) {
    throw new Error(await readErrorDetail(response))
  }
  if (!response.body) return

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    let boundary = buffer.indexOf('\n\n')
    while (boundary !== -1) {
      const block = buffer.slice(0, boundary)
      buffer = buffer.slice(boundary + 2)
      handleBlock(block, onEvent)
      boundary = buffer.indexOf('\n\n')
    }
  }

  buffer += decoder.decode()
  if (buffer.trim()) handleBlock(buffer, onEvent)
}

export function streamConsultation(
  sessionId: string,
  payload: {
    question: string
    rag_enabled: boolean
    web_search_enabled: boolean
    regenerate?: boolean
  },
  onEvent: (event: ConsultationStreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  return readEventStream(
    `${API_BASE}/consultations/${sessionId}/messages/stream`,
    payload,
    onEvent,
    signal,
  )
}

export function streamReview(
  payload: ReviewPayload,
  onEvent: (event: ReviewStreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  return readEventStream(`${API_BASE}/contracts/review/stream`, payload, onEvent, signal)
}