/** 与后端契约对应的前端类型（学生端用到的字段）。 */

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
  refresh_expires_in: number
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

export type ConsultationType = 'consultation' | 'suggestion' | 'complaint' | 'repair'
export type Visibility = 'public' | 'restricted'
export type ConsultationStatus = 'pending' | 'processing' | 'supervising' | 'closed' | 'cancelled'

export interface ConsultationSummary {
  id: number
  type: ConsultationType
  topic_id: number
  topic_name: string
  unit_id: number
  unit_name: string
  status: ConsultationStatus
  student_status: ConsultationStatus
  visibility: Visibility
  claimed: boolean
  row_version: number
  created_at: string
  updated_at: string
  closed_at: string | null
  summary: string
}

export interface TimelineEvent {
  id: number
  event_type: string
  actor_role: string | null
  text: string | null
  body: string | null
  public_body: string | null
  reason: string | null
  method?: string | null
  is_public?: boolean
  created_at: string
}

export interface ConsultationImage {
  image_id: number
  mime: string
  size_bytes: number
  url: string | null
}

export interface Evaluation {
  id: number
  kind: 'initial' | 'follow_up'
  rating: number
  comment: string | null
  is_public: boolean
  created_at: string
}

export interface Rectification {
  id: number
  round: number
  initiator: 'student' | 'unit'
  description: string
  resolution: string | null
  created_at: string
  resolved_at: string | null
}

export interface ContactRecord {
  id: number
  method: string
  result: string
  is_public: boolean
  created_at: string
}

export type PrivacyRequestType = 'redact' | 'visibility_change'
export type PrivacyRequestStatus = 'pending' | 'approved' | 'rejected' | 'withdrawn'

export interface PrivacyRequest {
  id: number
  consultation_id: number
  requester_id: number
  requester_name: string | null
  requester_role: Role | string
  request_type: PrivacyRequestType
  reason: string
  status: PrivacyRequestStatus
  decided_by: number | null
  decided_at: string | null
  decision_reason: string | null
  created_at: string
}

export interface ConsultationDetail extends ConsultationSummary {
  content: string
  public_content: string
  identity_visible_to_unit: boolean
  identity_visible_to_students: boolean
  phone_included: boolean
  phone: string | null
  final_reply: string | null
  claimed_by: number | null
  claimed_at: string | null
  stage_due_at: string | null
  cancelled_at: string | null
  events: TimelineEvent[]
  images: ConsultationImage[]
  evaluations: Evaluation[]
  rectifications: Rectification[]
  contact_records: ContactRecord[]
  student_id: number
}

export interface PublicConsultation {
  id: number
  type: ConsultationType
  topic_id: number
  topic_name: string
  unit_id: number
  unit_name: string
  author_name: string | null
  question: string
  answer: string | null
  closed_at: string | null
  created_at: string
  redacted: boolean
  faq: boolean
  events: TimelineEvent[]
  evaluations: Evaluation[]
  contact_records: ContactRecord[]
  images: ConsultationImage[]
}

export interface Unit {
  id: number
  code: string
  name: string
  kind: string
  description: string | null
  is_active: boolean
}

export interface Topic {
  id: number
  code: string
  name: string
  description: string | null
  is_active: boolean
}

export interface TopicUnit {
  id: number
  topic_id: number
  topic_name: string
  unit_id: number
  unit_name: string
  is_active: boolean
}

export interface ImageUploadResult {
  image_id: number
  url: string | null
}

// ── AI 智能问答 ──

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
  rating: 'up' | 'down'
}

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
