/** 与后端契约对应的前端类型（只声明本端用到的字段）。 */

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

export interface AdminUser {
  user_id: number
  username: string
  display_name: string
  role: Role
  student_no: string | null
  identity_category: string | null
  unit_id: number | null
  unit_code: string | null
  unit_name: string | null
  phone_masked: string | null
  has_phone: boolean
  is_active: boolean
  token_version: number
  created_at: string
  updated_at: string
}

export interface AdminUserDetail extends AdminUser {
  phone: string | null
  created_by: number | null
  updated_by: number | null
}

export interface UserAudit {
  id: number
  actor_user_id: number | null
  target_user_id: number
  action: string
  reason: string
  before_value: Record<string, unknown> | null
  after_value: Record<string, unknown> | null
  request_id: string | null
  created_at: string
}

export type UnitKind = 'department' | 'college'

export interface Unit {
  id: number
  code: string
  name: string
  kind: UnitKind
  description: string | null
  sort_order: number
  is_active: boolean
  source: 'admin' | 'simulation_snapshot'
  row_version: number
}

export interface Topic {
  id: number
  code: string
  name: string
  description: string | null
  sort_order: number
  is_active: boolean
  row_version: number
}

export interface TopicUnit {
  id: number
  topic_id: number
  topic_name: string
  unit_id: number
  unit_name: string
  is_active: boolean
}

export interface CalendarDay {
  date: string
  is_workday: boolean
  note: string | null
}

export interface CalendarWindow {
  start: string
  end: string
  workday_count: number
  days: CalendarDay[]
}

export interface DeadlineSetting {
  version: number
  workdays: number
  effective_from: string | null
  note: string | null
  updated_at: string
}

export interface DeadlineSettings {
  current: DeadlineSetting
  history: DeadlineSetting[]
}

export interface DirectoryAudit {
  id: number
  actor_user_id: number | null
  entity_type: 'unit' | 'topic' | 'topic_unit' | 'calendar' | 'deadline'
  entity_id: number
  action: string
  reason: string
  before_value: Record<string, unknown> | null
  after_value: Record<string, unknown> | null
  request_id: string | null
  created_at: string
}

export interface SensitiveMatch {
  type: string
  label: string
  snippet: string
}

export interface SensitiveFindingConsultation {
  id: number
  type: string
  topic_name: string
  unit_name: string
  visibility: string
  status: string
  closed_at: string | null
  row_version: number
}

export interface SensitiveFinding {
  id: number
  consultation_id: number
  source_type: 'public_content' | 'timeline_event' | 'final_reply' | string
  source_id: number | null
  source_label: string
  source_version: number
  matches: SensitiveMatch[]
  status: 'pending' | 'resolved' | 'ignored' | 'superseded' | string
  resolution_action: 'redact' | 'restrict' | 'ignore' | null
  resolution_reason: string | null
  resolved_by: number | null
  resolved_at: string | null
  created_at: string
  public_text: string
  original_text: string
  suggested_redacted_text: string
  consultation: SensitiveFindingConsultation | null
}

export interface AdminConsultationImage {
  image_id: number
  mime: string
  size_bytes: number
  url: string
  public_url: string | null
  redacted: boolean
  redacted_at: string | null
  redacted_by: number | null
  redaction_reason: string | null
}

export interface AdminConsultationImages {
  consultation_id: number
  type: string
  topic_name: string
  unit_name: string
  closed_at: string | null
  row_version: number
  images: AdminConsultationImage[]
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

export interface PrivacyRedactionText {
  current: string
  suggested: string
}

export interface PrivacyRedactionProgressItem extends PrivacyRedactionText {
  event_id: number
}

export interface PrivacyRedactionPreview {
  request_id: number
  consultation_id: number
  public_content: PrivacyRedactionText
  progress_events: PrivacyRedactionProgressItem[]
  final_reply: PrivacyRedactionText | null
}
