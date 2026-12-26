export type Role = 'student' | 'staff' | 'admin'

export interface Page<T> { items: T[]; page: number; page_size: number; total: number }

export interface LoginResponse {
  access_token: string; token_type: string; expires_in: number; refresh_token: string; refresh_expires_in: number; user: SelfUser
}

export interface SelfUser {
  user_id: number; username: string; display_name: string; role: Role; student_no: string | null; identity_category: string | null; unit_id: number | null; unit_code: string | null; unit_name: string | null; phone: string | null; has_phone: boolean; is_active: boolean
}

export type ConsultationType = 'consultation' | 'suggestion' | 'complaint' | 'repair'
export type ConsultationStatus = 'pending' | 'processing' | 'supervising' | 'closed' | 'cancelled'

export interface UnitConsultationSummary {
  id: number; type: ConsultationType; topic_id: number; topic_name: string; unit_id: number; unit_name: string; status: ConsultationStatus; student_status: ConsultationStatus; visibility: string; claimed: boolean; row_version: number; created_at: string; updated_at: string; closed_at: string | null; summary: string; claimed_by: number | null
}

export interface TimelineEvent {
  id: number; event_type: string; actor_id: number | null; actor_role: string | null; actor_unit_id: number | null; body: string | null; public_body: string | null; reason: string | null; payload: Record<string, unknown> | null; created_at: string
}

export interface ConsultationImage {
  image_id: number; mime: string; size_bytes: number; url: string | null
}

export interface Evaluation {
  id: number; kind: 'initial' | 'follow_up'; rating: number; comment: string | null; is_public: boolean; created_at: string
}

export interface Rectification {
  id: number; round: number; initiator: 'student' | 'unit'; description: string; resolution: string | null; created_at: string; resolved_at: string | null
}

export interface ContactRecord {
  id: number; method: string; result: string; is_public: boolean; created_at: string
}

export interface StudentInfo {
  display_name: string | null; student_no: string | null; identity_category: string | null; unit_name: string | null
}

export interface UnitConsultationDetail extends UnitConsultationSummary {
  content: string; public_content: string; identity_visible_to_unit: boolean; phone_included: boolean; final_reply: string | null; claimed_at: string | null; stage_due_at: string | null; cancelled_at: string | null
  events: TimelineEvent[]; images: ConsultationImage[]; evaluations: Evaluation[]; rectifications: Rectification[]; contact_records: ContactRecord[]
  student_id: number; phone: string | null; student: StudentInfo | null
}

export interface FaqNomination {
  id: number; consultation_id: number; reason: string; status: string; decision_reason: string | null; created_at: string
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