import { http, withIdempotencyKey } from '@/api/client'
import type { Page, UnitConsultationDetail, UnitConsultationSummary, FaqNomination } from '@/types/api'

export async function fetchUnitConsultations(params: {
  page?: number; page_size?: number; status?: string; keyword?: string; mine?: boolean
}): Promise<Page<UnitConsultationSummary>> {
  const { data } = await http.get<Page<UnitConsultationSummary>>('/api/v1/unit/consultations', { params })
  return data
}

export async function fetchUnitConsultation(id: number): Promise<UnitConsultationDetail> {
  const { data } = await http.get<UnitConsultationDetail>(`/api/v1/unit/consultations/${id}`)
  return data
}

export interface ClaimConsultationResult {
  consultation_id: number
  status: string
  row_version: number
}

export async function claimConsultation(
  id: number,
  payload: { expected_version?: number },
  key: string,
): Promise<ClaimConsultationResult> {
  const { data } = await http.post<ClaimConsultationResult>(
    `/api/v1/consultations/${id}/claim`,
    payload,
    { headers: withIdempotencyKey(key) },
  )
  return data
}

export async function transferConsultation(id: number, payload: { target_user_id: number; reason: string }, key: string): Promise<UnitConsultationDetail> {
  const { data } = await http.post<UnitConsultationDetail>(`/api/v1/consultations/${id}/transfer`, payload, { headers: withIdempotencyKey(key) })
  return data
}

export async function supplementRequest(id: number, payload: { reason: string }, key: string): Promise<UnitConsultationDetail> {
  const { data } = await http.post<UnitConsultationDetail>(`/api/v1/consultations/${id}/supplement-request`, payload, { headers: withIdempotencyKey(key) })
  return data
}

export async function publishProgress(id: number, payload: { content: string; public_body?: string }, key: string): Promise<UnitConsultationDetail> {
  const { data } = await http.post<UnitConsultationDetail>(`/api/v1/consultations/${id}/progress`, payload, { headers: withIdempotencyKey(key) })
  return data
}

export async function finalReply(id: number, payload: { content: string; public_body?: string }, key: string): Promise<UnitConsultationDetail> {
  const { data } = await http.post<UnitConsultationDetail>(`/api/v1/consultations/${id}/final-reply`, payload, { headers: withIdempotencyKey(key) })
  return data
}

export interface RectificationResult {
  consultation_id: number
  rectification_id: number
  round: number
  status: string
}

export async function addRectification(
  id: number,
  payload: { description: string; expected_version?: number },
  key: string,
): Promise<RectificationResult> {
  const { data } = await http.post<RectificationResult>(
    `/api/v1/consultations/${id}/rectifications`,
    payload,
    { headers: withIdempotencyKey(key) },
  )
  return data
}

export async function withdrawReply(id: number, reason: string, key: string): Promise<UnitConsultationDetail> {
  const { data } = await http.post<UnitConsultationDetail>(`/api/v1/consultations/${id}/withdraw-reply`, { reason }, { headers: withIdempotencyKey(key) })
  return data
}

export async function addContactRecord(id: number, payload: { method: string; result: string; is_public: boolean }, key: string): Promise<UnitConsultationDetail> {
  const { data } = await http.post<UnitConsultationDetail>(`/api/v1/consultations/${id}/contact-records`, payload, { headers: withIdempotencyKey(key) })
  return data
}

export async function closeConsultation(id: number, key: string): Promise<UnitConsultationDetail> {
  const { data } = await http.post<UnitConsultationDetail>(`/api/v1/consultations/${id}/close`, {}, { headers: withIdempotencyKey(key) })
  return data
}

export async function readPhone(id: number): Promise<{ phone: string }> {
  const { data } = await http.get<{ phone: string }>(`/api/v1/consultations/${id}/phone`)
  return data
}

export async function nominateFaq(consultationId: number, reason: string, key: string): Promise<FaqNomination> {
  const { data } = await http.post<FaqNomination>('/api/v1/faq/nominations', { consultation_id: consultationId, reason }, { headers: withIdempotencyKey(key) })
  return data
}

export async function fetchMyNominations(): Promise<FaqNomination[]> {
  const { data } = await http.get<Page<FaqNomination>>('/api/v1/faq/nominations', { params: { page_size: 100 } })
  return data.items
}
