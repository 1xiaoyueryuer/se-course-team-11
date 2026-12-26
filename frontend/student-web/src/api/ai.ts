/** AI 问答 API：聊天（SSE 流式 / JSON）、会话、反馈、来源浏览。 */

import { http, tokenStore } from '@/api/client'
import type {
  ChatResponse,
  Citation,
  Conversation,
  ConversationDetail,
  Feedback,
  ImportedConsultation,
  ImportedDetail,
  Page,
} from '@/types/api'

/** 语料时效边界（与后端 CORPUS_CUTOFF_NOTICE 保持一致）。 */
export const CORPUS_CUTOFF_NOTICE =
  '公开答复语料截至 2026-10-29，无后续更新；请以最新正式答复或相关部门确认为准。'

// ── 聊天 ──

export async function chat(
  question: string,
  conversationId?: number,
): Promise<ChatResponse> {
  const { data } = await http.post<ChatResponse>('/api/v1/ai/chat', {
    question,
    conversation_id: conversationId ?? null,
  })
  return data
}

export interface ChatStreamHandlers {
  signal?: AbortSignal
  onMeta?: (conversationId: number) => void
  onDelta?: (content: string) => void
  onCitations?: (items: Citation[]) => void
  onDone?: (payload: { has_basis?: boolean; transfer_hint?: boolean }) => void
}

/**
 * SSE 流式聊天：POST /api/v1/ai/chat，事件序列 meta → delta* → citations → done | error。
 * 收到 error 事件或连接异常时抛出 Error（不伪造回答）；主动 abort 时抛出 AbortError。
 */
export async function chatStream(
  question: string,
  conversationId: number | undefined,
  handlers: ChatStreamHandlers,
): Promise<void> {
  const baseURL = import.meta.env.VITE_API_BASE_URL ?? ''
  const token = tokenStore.get()
  const response = await fetch(`${baseURL}/api/v1/ai/chat`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({
      question,
      conversation_id: conversationId ?? null,
      stream: true,
    }),
    signal: handlers.signal,
  })

  if (!response.ok) {
    let message = `请求失败（HTTP ${response.status}）`
    try {
      const body = (await response.json()) as { message?: string }
      if (body.message) message = body.message
    } catch { /* 非 JSON 错误体，保留默认提示 */ }
    throw new Error(message)
  }
  if (!response.body) {
    throw new Error('浏览器不支持流式响应，请重试或转人工咨询')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  let eventName = 'message'
  let dataLines: string[] = []
  let doneReceived = false

  const flushEvent = () => {
    const raw = dataLines.join('\n')
    dataLines = []
    if (!raw) return
    let payload: Record<string, unknown>
    try {
      payload = JSON.parse(raw) as Record<string, unknown>
    } catch {
      return
    }
    switch (eventName) {
      case 'meta':
        if (typeof payload.conversation_id === 'number') {
          handlers.onMeta?.(payload.conversation_id)
        }
        break
      case 'delta':
        if (typeof payload.content === 'string') {
          handlers.onDelta?.(payload.content)
        }
        break
      case 'citations':
        if (Array.isArray(payload.items)) {
          handlers.onCitations?.(payload.items as Citation[])
        }
        break
      case 'done':
        doneReceived = true
        handlers.onDone?.({
          has_basis: typeof payload.has_basis === 'boolean' ? payload.has_basis : undefined,
          transfer_hint: typeof payload.transfer_hint === 'boolean' ? payload.transfer_hint : undefined,
        })
        break
      case 'error':
        throw new Error(
          typeof payload.message === 'string'
            ? payload.message
            : '生成失败，请稍后重试或转人工咨询。',
        )
      default:
        break
    }
  }

  const consumeLine = (line: string) => {
    const normalized = line.replace(/\r$/, '')
    if (normalized === '') {
      flushEvent()
      eventName = 'message'
    } else if (normalized.startsWith('event:')) {
      eventName = normalized.slice(6).trim()
    } else if (normalized.startsWith('data:')) {
      dataLines.push(normalized.slice(5).trimStart())
    }
  }

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      let newlineIndex: number
      while ((newlineIndex = buffer.indexOf('\n')) !== -1) {
        consumeLine(buffer.slice(0, newlineIndex))
        buffer = buffer.slice(newlineIndex + 1)
      }
    }
    if (buffer.length > 0) {
      consumeLine(buffer)
    }
    flushEvent()
    if (!doneReceived) {
      throw new Error('流式响应异常中断，未收到完整答复；请重试或转人工咨询。')
    }
  } finally {
    reader.releaseLock()
  }
}

// ── 会话 ──

export async function listConversations(page: number, pageSize: number): Promise<Page<Conversation>> {
  const { data } = await http.get<Page<Conversation>>('/api/v1/ai/conversations', {
    params: { page, page_size: pageSize },
  })
  return data
}

export async function getConversation(id: number): Promise<ConversationDetail> {
  const { data } = await http.get<ConversationDetail>(`/api/v1/ai/conversations/${id}`)
  return data
}

export async function createConversation(title?: string): Promise<{ id: number; title: string }> {
  const { data } = await http.post('/api/v1/ai/conversations', { title })
  return data
}

export async function deleteConversation(id: number): Promise<void> {
  await http.delete(`/api/v1/ai/conversations/${id}`)
}

// ── 反馈 ──

export async function sendFeedback(messageId: number, rating: 'up' | 'down'): Promise<Feedback> {
  const { data } = await http.post<Feedback>(`/api/v1/ai/messages/${messageId}/feedback`, { rating })
  return data
}

// ── 来源浏览 ──

export async function listSources(
  page: number,
  pageSize: number,
  filters?: { unit_name?: string; status?: string; keyword?: string },
): Promise<Page<ImportedConsultation>> {
  const { data } = await http.get<Page<ImportedConsultation>>('/api/v1/ai/sources', {
    params: { page, page_size: pageSize, ...filters },
  })
  return data
}

export async function getSource(id: number): Promise<ImportedDetail> {
  const { data } = await http.get<ImportedDetail>(`/api/v1/ai/sources/${id}`)
  return data
}