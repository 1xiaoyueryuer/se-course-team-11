/** 隐私申请 API：目标单位经办人可对已办结公开咨询申请打码或转受限。 */

import { http, withIdempotencyKey } from '@/api/client'
import type { Page, PrivacyRequest, PrivacyRequestType } from '@/types/api'

export interface PrivacyRequestCreatePayload {
  consultation_id: number
  request_type: PrivacyRequestType
  reason: string
}

export async function createPrivacyRequest(
  payload: PrivacyRequestCreatePayload,
  idempotencyKey: string,
): Promise<PrivacyRequest> {
  const { data } = await http.post<PrivacyRequest>('/api/v1/privacy-requests', payload, {
    headers: withIdempotencyKey(idempotencyKey),
  })
  return data
}

export async function listPrivacyRequests(params: {
  page?: number
  page_size?: number
  status?: string
  consultation_id?: number
}): Promise<Page<PrivacyRequest>> {
  const { data } = await http.get<Page<PrivacyRequest>>('/api/v1/privacy-requests', {
    params,
  })
  return data
}

export async function withdrawPrivacyRequest(
  requestId: number,
  idempotencyKey: string,
): Promise<PrivacyRequest> {
  const { data } = await http.post<PrivacyRequest>(
    `/api/v1/privacy-requests/${requestId}/withdraw`,
    {},
    { headers: withIdempotencyKey(idempotencyKey) },
  )
  return data
}
