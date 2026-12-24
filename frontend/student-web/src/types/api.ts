/** 与后端契约对应的前端类型。 */

export type Role = 'student' | 'staff' | 'admin'

export interface Page<T> {
  items: T[]
  page: number
  page_size: number
  total: number
}

export interface LoginResponse {
  access_token: string
  token_type: string
  expires_in: number
  refresh_token: string
  user: SelfUser
}

export interface SelfUser {
  user_id: number
  username: string
  display_name: string
  role: Role
  student_no: string | null
  identity_category: string | null
  unit_id: number | null
  unit_code: string | null
  unit_name: string | null
  phone: string | null
  has_phone: boolean
  is_active: boolean
}

// ── AI 问答 ──

export interface Citation {
  rank: number
  consultation_id: string
  unit_name: string
  published_at: string | null
  source_url: string
  snippet: string
  referenced: boolean
}

export interface ChatMessage {
  id: number
  conversation_id: number
  role: 'user' | 'assistant'
  content: string
  generation_status: 'completed' | 'stopped' | 'failed'
  has_basis: boolean | null
  error_message: string | null
  model: string | null
  latency_ms: number | null
  created_at: string
  citations: Citation[]
}

export interface ChatResponse {
  conversation_id: number
  message: ChatMessage
  answered: boolean
  transfer_hint: boolean
}

export interface Conversation {
  id: number
  title: string
  created_at: string
  updated_at: string
}

export interface ConversationDetail extends Conversation {
  messages: ChatMessage[]
}

export interface Feedback {
  message_id: number
  rating: 'up' | 'down' | null
}

// ── 来源浏览 ──

export interface ImportedConsultation {
  id: number
  consultation_id: string
  unit_name: string
  status: string
  question: string
  asked_at: string | null
  answered_at: string | null
  event_count: number
  image_count: number
  source_url: string
}

export interface ImportedEvent {
  seq: number
  status_text: string
  status_code: string
  occurred_at: string | null
  unit_label: string
  unit_name: string
  content_label: string
  content: string | null
  image_count: number
}

export interface ImportedDetail extends ImportedConsultation {
  answer: string | null
  events: ImportedEvent[]
}