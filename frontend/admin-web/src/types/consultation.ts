/** 管理员咨询处置与常见问题审批用到的契约类型（字段与后端白名单视图对应）。 */

export type ConsultationType = 'consultation' | 'suggestion' | 'complaint' | 'repair'
export type ConsultationStatus = 'pending' | 'processing' | 'supervising' | 'closed' | 'cancelled'
export type ConsultationVisibility = 'public' | 'restricted'

export interface AdminConsultationSummary {
  id: number
  type: ConsultationType
  topic_id: number
  topic_name: string
  unit_id: number
  unit_name: string
  status: ConsultationStatus
  student_status: ConsultationStatus
  visibility: ConsultationVisibility
  claimed: boolean
  claimed_by: number | null
  row_version: number
  created_at: string
  updated_at: string
  closed_at: string | null
  summary: string
}

export interface AdminTimelineEvent {
  id: number
  event_type: string
  actor_id: number | null
  actor_role: string | null
  actor_unit_id: number | null
  body: string | null
  public_body: string | null
  reason: string | null
  visibility: string
  payload: Record<string, unknown>
  created_at: string
}

export interface ConsultationImage {
  image_id: number
  mime: string
  size_bytes: number
  url: string | null
}

export interface ConsultationEvaluation {
  id: number
  kind: 'initial' | 'follow_up'
  rating: number
  comment: string | null
  is_public: boolean
  created_at: string
}

export interface ConsultationRectification {
  id: number
  round: number
  initiator: 'student' | 'unit'
  description: string
  resolution: string | null
  created_at: string
  resolved_at: string | null
}

export interface ConsultationContactRecord {
  id: number
  method: string
  result: string
  is_public: boolean
  created_at: string
}

export interface AdminStudentProjection {
  display_name: string | null
  student_no: string | null
  identity_category: string | null
  unit_name: string | null
}

export interface AdminConsultationDetail extends AdminConsultationSummary {
  content: string
  public_content: string
  identity_visible_to_unit: boolean
  phone_included: boolean
  final_reply: string | null
  claimed_at: string | null
  stage_due_at: string | null
  cancelled_at: string | null
  events: AdminTimelineEvent[]
  images: ConsultationImage[]
  evaluations: ConsultationEvaluation[]
  rectifications: ConsultationRectification[]
  contact_records: ConsultationContactRecord[]
  student_id: number
  student: AdminStudentProjection | null
  phone: string | null
}

export type FaqNominationStatus = 'pending' | 'approved' | 'rejected'

export interface FaqNomination {
  id: number
  consultation_id: number
  unit_id: number
  proposer_id: number
  reason: string
  status: FaqNominationStatus
  decided_by: number | null
  decided_at: string | null
  decision_reason: string | null
  created_at: string
}
