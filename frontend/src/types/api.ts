export type Role = "student" | "staff";

export type UnitType = "department" | "college";

export type TicketStatus = "submitted" | "processing" | "replied" | "closed";

export type TicketEventType = "submit" | "accept" | "reply" | "close";

export type TicketAction = "accept" | "reply" | "close";

export type TicketSort = "latest" | "oldest";

export interface Unit {
  id: number;
  code: string;
  name: string;
  unit_type: UnitType;
  description: string | null;
}

export interface UnitBrief {
  id: number;
  name: string;
}

export interface User {
  id: number;
  username: string;
  role: Role;
  display_name: string | null;
  phone: string | null;
  unit: Unit | null;
}

export interface Session {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export interface RegisterPayload {
  student_no: string;
  phone: string;
  password: string;
  display_name?: string;
}

export interface LoginPayload {
  username: string;
  password: string;
}

export interface ChangePasswordPayload {
  current_password: string;
  new_password: string;
}

export interface MessageResponse {
  message: string;
}

export interface UnitListResponse {
  items: Unit[];
}

export interface StudentBrief {
  student_no: string;
  display_name: string | null;
}

export interface TicketCore {
  id: number;
  public_no: string;
  unit: UnitBrief;
  content: string;
  contact_phone: string | null;
  status: TicketStatus;
  created_at: string;
  updated_at: string;
}

export interface TicketImage {
  id: number;
  original_name: string;
  mime: string;
  byte_size: number;
  created_at: string;
}

export interface TicketEvent {
  id: number;
  event_type: TicketEventType;
  status_after: TicketStatus;
  content: string | null;
  actor_unit: UnitBrief;
  created_at: string;
}

export interface TicketDetail {
  ticket: TicketCore;
  student: StudentBrief | null;
  images: TicketImage[];
  events: TicketEvent[];
}

export interface TicketStaffDetail extends TicketDetail {
  allowed_actions: TicketAction[];
}

export interface TicketListItem {
  id: number;
  public_no: string;
  unit: UnitBrief;
  content_excerpt: string;
  status: TicketStatus;
  image_count: number;
  created_at: string;
  updated_at: string;
}

export interface TicketListResponse {
  items: TicketListItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface TicketMineItem {
  id: number;
  public_no: string;
  unit: UnitBrief;
  content_excerpt: string;
  status: TicketStatus;
  last_event_at: string;
  created_at: string;
}

export interface TicketMineListResponse {
  items: TicketMineItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface StaffTicketItem {
  id: number;
  public_no: string;
  student: StudentBrief;
  contact_phone: string;
  content_excerpt: string;
  status: TicketStatus;
  last_event_at: string;
  created_at: string;
}

export interface StaffTicketListResponse {
  items: StaffTicketItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface TicketListParams {
  unit_id?: number;
  status?: TicketStatus;
  keyword?: string;
  page?: number;
  page_size?: number;
  sort?: TicketSort;
}

export interface StaffTicketListParams {
  unit_id?: number;
  status?: TicketStatus;
  keyword?: string;
  page?: number;
  page_size?: number;
  sort?: TicketSort;
}

export interface MyTicketListParams {
  status?: TicketStatus;
  page?: number;
  page_size?: number;
}

export interface CreateTicketPayload {
  unit_id: number;
  content: string;
  contact_phone?: string;
  images: File[];
}

export interface TicketEventPayload {
  event_type: TicketAction;
  content?: string;
}

export interface TicketStatusResult {
  id: number;
  status: TicketStatus;
  updated_at: string;
}

export interface TicketEventResult {
  ticket: TicketStatusResult;
  event: TicketEvent;
  allowed_actions: TicketAction[];
}

export interface TicketCardData {
  id: number;
  public_no: string;
  // 学生提问带单位目录的 id；意见通历史问答只有单位名称，故 id 可缺省。
  unit?: { id?: number; name: string };
  content_excerpt: string;
  status: TicketStatus;
  created_at: string;
  image_count?: number;
  last_event_at?: string;
  student?: StudentBrief;
  contact_phone?: string;
}

// --- F07 问题广场聚合展示 ---

export type SquareSource = "ticket" | "qa";

export interface SquareItem extends TicketCardData {
  kind: SquareSource;
  status_label?: string;
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    details: Record<string, unknown> | null;
  };
}

// --- F07 意见通问答 ---

export type QaStatus = "submitted" | "replied" | "closed";

export type QaEventStatus = "submitted" | "replied" | "closed" | "followup";

export interface KnowledgeQaItem {
  id: number;
  consultation_id: string;
  unit_name: string;
  question_excerpt: string;
  answer_excerpt: string | null;
  status: QaStatus;
  asked_at: string | null;
  answered_at: string | null;
  event_count: number;
  image_count: number;
  collected_at: string;
}

export interface KnowledgeQaListResponse {
  items: KnowledgeQaItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface KnowledgeQaImage {
  id: number;
  original_name: string;
  mime: string;
  byte_size: number;
}

export interface KnowledgeQaEvent {
  id: number;
  seq: number;
  status_code: QaEventStatus;
  status_text: string;
  occurred_at: string | null;
  unit_label: string;
  unit_name: string;
  content_label: string;
  content: string | null;
  images: KnowledgeQaImage[];
}

export interface KnowledgeQaCore {
  id: number;
  consultation_id: string;
  unit_name: string;
  question: string;
  answer: string | null;
  status: QaStatus;
  asked_at: string | null;
  answered_at: string | null;
  source_url: string;
  collected_at: string;
  event_count: number;
  image_count: number;
}

export interface KnowledgeQaDetail {
  qa: KnowledgeQaCore;
  events: KnowledgeQaEvent[];
}

export interface KnowledgeQaStats {
  total: number;
  unit_count: number;
  image_count: number;
  status_counts: {
    submitted: number;
    replied: number;
    closed: number;
  };
  earliest_asked_at: string | null;
  latest_asked_at: string | null;
  units: { unit_name: string; count: number }[];
}

export interface KnowledgeQaListParams {
  unit_name?: string;
  status?: QaStatus;
  keyword?: string;
  page?: number;
  page_size?: number;
  sort?: TicketSort;
}
