/** 咨询 API：提交、我的咨询、追加、评价、整改、图片。 */

import { http, withIdempotencyKey } from '@/api/client'
import type {
  ConsultationDetail,
  ConsultationSummary,
  ImageUploadResult,
  Page,
} from '@/types/api'

export interface CreateConsultationPayload {
  type: string
  topic_id: number
  unit_id: number
  content: string
  image_ids: number[]
  visibility: string
  identity_visible_to_unit: boolean
  identity_visible_to_students: boolean
  phone_included: boolean
  confirm_visibility: true
}

export interface UpdateConsultationPayload {
  content: string
  public_content?: string
  image_ids: number[]
  visibility?: string
  identity_visible_to_unit?: boolean
  identity_visible_to_students?: boolean
  phone_included?: boolean
}

export interface MessagePayload {
  body: string
}

export interface EvaluationPayload {
  rating: number
  comment?: string
  is_public: boolean
}

export interface RectificationPayload {
  description: string
}

export interface CreateConsultationResult {
  consultation_id: number
  status: string
  row_version: number
}

export async function createConsultation(
  payload: CreateConsultationPayload,
  idempotencyKey: string,
): Promise<CreateConsultationResult> {
  const { data } = await http.post<CreateConsultationResult>(
    '/api/v1/consultations',
    payload,
    { headers: withIdempotencyKey(idempotencyKey) },
  )
  return data
}

export async function updateConsultation(
  id: number,
  payload: UpdateConsultationPayload,
): Promise<ConsultationDetail> {
  const { data } = await http.patch<ConsultationDetail>(
    `/api/v1/consultations/${id}`,
    payload,
  )
  return data
}

export async function cancelConsultation(id: number): Promise<ConsultationDetail> {
  const { data } = await http.post<ConsultationDetail>(`/api/v1/consultations/${id}/cancel`)
  return data
}

export async function fetchMyConsultations(params: {
  page?: number
  page_size?: number
  status?: string
  keyword?: string
}): Promise<Page<ConsultationSummary>> {
  const { data } = await http.get<Page<ConsultationSummary>>('/api/v1/me/consultations', { params })
  return data
}

export async function fetchMyConsultation(id: number): Promise<ConsultationDetail> {
  const { data } = await http.get<ConsultationDetail>(`/api/v1/me/consultations/${id}`)
  return data
}

export async function addMessage(
  consultationId: number,
  payload: MessagePayload,
  idempotencyKey: string,
): Promise<ConsultationDetail> {
  const { data } = await http.post<ConsultationDetail>(
    `/api/v1/consultations/${consultationId}/messages`,
    payload,
    { headers: withIdempotencyKey(idempotencyKey) },
  )
  return data
}

export async function addEvaluation(
  consultationId: number,
  payload: EvaluationPayload,
  idempotencyKey: string,
): Promise<ConsultationDetail> {
  const { data } = await http.post<ConsultationDetail>(
    `/api/v1/consultations/${consultationId}/evaluations`,
    payload,
    { headers: withIdempotencyKey(idempotencyKey) },
  )
  return data
}

export async function addFollowUpEvaluation(
  consultationId: number,
  payload: EvaluationPayload,
  idempotencyKey: string,
): Promise<ConsultationDetail> {
  const { data } = await http.post<ConsultationDetail>(
    `/api/v1/consultations/${consultationId}/evaluations/follow-up`,
    payload,
    { headers: withIdempotencyKey(idempotencyKey) },
  )
  return data
}

export async function addRectification(
  consultationId: number,
  payload: RectificationPayload,
  idempotencyKey: string,
): Promise<ConsultationDetail> {
  const { data } = await http.post<ConsultationDetail>(
    `/api/v1/consultations/${consultationId}/rectifications`,
    payload,
    { headers: withIdempotencyKey(idempotencyKey) },
  )
  return data
}

export async function confirmResolved(
  consultationId: number,
  idempotencyKey: string,
): Promise<ConsultationDetail> {
  const { data } = await http.post<ConsultationDetail>(
    `/api/v1/consultations/${consultationId}/confirm-resolved`,
    {},
    { headers: withIdempotencyKey(idempotencyKey) },
  )
  return data
}

export async function uploadImage(file: File): Promise<ImageUploadResult> {
  const form = new FormData()
  form.append('file', file)
  const { data } = await http.post<ImageUploadResult>('/api/v1/images', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return data
}
