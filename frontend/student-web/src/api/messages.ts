import { http } from '@/api/client'
import type { Page } from '@/types/api'
import type { MessageItem, MessageReadResult } from '@/types/messages'

export interface MessageQuery {
  page?: number
  page_size?: number
  type?: string
  unread?: boolean
}

export async function listMessages(query: MessageQuery = {}): Promise<Page<MessageItem>> {
  const { data } = await http.get<Page<MessageItem>>('/api/v1/messages', { params: query })
  return data
}

export async function fetchUnreadCount(): Promise<number> {
  const { data } = await http.get<{ count: number }>('/api/v1/messages/unread-count')
  return data.count
}

export async function markMessageRead(messageId: number): Promise<MessageReadResult> {
  const { data } = await http.post<MessageReadResult>(`/api/v1/messages/${messageId}/read`)
  return data
}
