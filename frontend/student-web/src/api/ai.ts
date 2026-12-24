/** AI 问答 API：聊天、会话、反馈、来源浏览。 */

import { http } from '@/api/client'
import type {
  ChatResponse,
  Conversation,
  ConversationDetail,
  Feedback,
  ImportedConsultation,
  ImportedDetail,
  Page,
} from '@/types/api'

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