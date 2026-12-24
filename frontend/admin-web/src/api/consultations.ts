/** 管理员咨询处置与常见问题审批接口（仅管理员；权限最终由服务端复核）。 */

import { http, newIdempotencyKey, withIdempotencyKey } from '@/api/client'
import type { Page } from '@/types/api'
import type {
  AdminConsultationDetail,
  AdminConsultationSummary,
  FaqNomination,
  FaqNominationStatus,
} from '@/types/consultation'

export interface AdminConsultationQuery {
  page?: number
  page_size?: number
  status?: string
  unit_id?: number
  unclaimed?: boolean
}

export interface AdminAssignBody {
  target_user_id: number
  reason: string
  expected_version?: number
}

export interface AdminDirectUpdateBody {
  content?: string
  visibility?: 'public' | 'restricted'
  identity_visible_to_unit?: boolean
  reason: string
  expected_version?: number
}

export interface AdminCloseBody {
  reason: string
  note?: string
  expected_version?: number
}

export interface AdminVoidBody {
  reason: string
  expected_version?: number
}

export interface FaqNominationQuery {
  status?: FaqNominationStatus | ''
  page?: number
  page_size?: number
}

export interface FaqDecisionBody {
  status: 'approved' | 'rejected'
  decision_reason: string
}

export async function listAdminConsultations(
  query: AdminConsultationQuery,
): Promise<Page<AdminConsultationSummary>> {
  const { data } = await http.get<Page<AdminConsultationSummary>>('/api/v1/admin/consultations', {
    params: query,
  })
  return data
}

export async function fetchAdminConsultation(consultationId: number): Promise<AdminConsultationDetail> {
  const { data } = await http.get<AdminConsultationDetail>(
    `/api/v1/admin/consultations/${consultationId}`,
  )
  return data
}

async function adminWrite<T>(path: string, body: object): Promise<T> {
  const { data } = await http.post<T>(path, body, {
    headers: withIdempotencyKey(newIdempotencyKey()),
  })
  return data
}

export async function assignAdminConsultation(
  consultationId: number,
  body: AdminAssignBody,
): Promise<{ consultation_id: number; claimed_by: number; unit_id: number }> {
  return adminWrite(
    `/api/v1/admin/consultations/${consultationId}/assign`,
    body,
  )
}

export async function reassignAdminConsultation(
  consultationId: number,
  body: AdminAssignBody,
): Promise<{ consultation_id: number; claimed_by: number; unit_id: number }> {
  return adminWrite(
    `/api/v1/admin/consultations/${consultationId}/reassign`,
    body,
  )
}

export async function directUpdateAdminConsultation(
  consultationId: number,
  body: AdminDirectUpdateBody,
): Promise<{ consultation_id: number; row_version: number }> {
  return adminWrite(
    `/api/v1/admin/consultations/${consultationId}/direct-update`,
    body,
  )
}

export async function directCloseAdminConsultation(
  consultationId: number,
  body: AdminCloseBody,
): Promise<{ consultation_id: number; status: string }> {
  return adminWrite(
    `/api/v1/admin/consultations/${consultationId}/direct-close`,
    body,
  )
}

export async function voidAdminConsultation(
  consultationId: number,
  body: AdminVoidBody,
): Promise<{ consultation_id: number; status: string }> {
  return adminWrite(
    `/api/v1/admin/consultations/${consultationId}/void`,
    body,
  )
}

export async function listFaqNominations(
  query: FaqNominationQuery,
): Promise<Page<FaqNomination>> {
  const params: Record<string, string | number> = { page: query.page ?? 1, page_size: query.page_size ?? 20 }
  if (query.status) params.status = query.status
  const { data } = await http.get<Page<FaqNomination>>('/api/v1/faq/nominations', { params })
  return data
}

export async function decideFaqNomination(
  nominationId: number,
  body: FaqDecisionBody,
): Promise<FaqNomination> {
  const { data } = await http.patch<FaqNomination>(
    `/api/v1/faq/nominations/${nominationId}`,
    body,
    { headers: withIdempotencyKey(newIdempotencyKey()) },
  )
  return data
}
