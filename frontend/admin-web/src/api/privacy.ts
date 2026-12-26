/** 敏感信息提示与隐私申请管理接口（仅学校管理员）。 */

import { http, newIdempotencyKey, withIdempotencyKey } from '@/api/client'
import type {
  Page,
  PrivacyRedactionPreview,
  PrivacyRequest,
  SensitiveFinding,
} from '@/types/api'

export interface SensitiveDecisionResult {
  finding: SensitiveFinding
  publication_action: 'replaced' | 'retracted' | 'none' | string
}

export async function listSensitiveFindings(params: {
  page?: number
  page_size?: number
  status?: string
}): Promise<Page<SensitiveFinding>> {
  const { data } = await http.get<Page<SensitiveFinding>>('/api/v1/admin/sensitive-findings', {
    params,
  })
  return data
}

export async function redactSensitiveFinding(
  id: number,
  redactedContent: string,
  reason: string,
): Promise<SensitiveDecisionResult> {
  const { data } = await http.post<SensitiveDecisionResult>(
    `/api/v1/admin/sensitive-findings/${id}/redact`,
    { redacted_content: redactedContent, reason },
    { headers: withIdempotencyKey(newIdempotencyKey()) },
  )
  return data
}

export async function updateSensitivePublicText(
  id: number,
  publicText: string,
  reason: string,
): Promise<SensitiveDecisionResult> {
  const { data } = await http.patch<SensitiveDecisionResult>(
    `/api/v1/admin/sensitive-findings/${id}/public-text`,
    { public_text: publicText, reason },
    { headers: withIdempotencyKey(newIdempotencyKey()) },
  )
  return data
}

export async function restrictSensitiveFinding(
  id: number,
  reason: string,
): Promise<SensitiveDecisionResult> {
  const { data } = await http.post<SensitiveDecisionResult>(
    `/api/v1/admin/sensitive-findings/${id}/restrict`,
    { reason },
    { headers: withIdempotencyKey(newIdempotencyKey()) },
  )
  return data
}

export async function ignoreSensitiveFinding(
  id: number,
  reason: string,
): Promise<SensitiveDecisionResult> {
  const { data } = await http.post<SensitiveDecisionResult>(
    `/api/v1/admin/sensitive-findings/${id}/ignore`,
    { reason },
    { headers: withIdempotencyKey(newIdempotencyKey()) },
  )
  return data
}

export interface PrivacyDecisionBody {
  status: 'approved' | 'rejected'
  decision_reason: string
  redacted_content?: string
  redacted_progress?: Record<number, string>
  redacted_final_reply?: string
}

export interface PrivacyDecisionResult {
  request: PrivacyRequest
  publication_action: 'replaced' | 'retracted' | 'none' | string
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

export async function decidePrivacyRequest(
  id: number,
  body: PrivacyDecisionBody,
): Promise<PrivacyDecisionResult> {
  const { data } = await http.patch<PrivacyDecisionResult>(
    `/api/v1/privacy-requests/${id}`,
    body,
    { headers: withIdempotencyKey(newIdempotencyKey()) },
  )
  return data
}

/** 批准打码前读取公开正文、阶段进展与最终答复的当前值及建议遮挡文本。 */
export async function fetchPrivacyRedactionPreview(
  requestId: number,
): Promise<PrivacyRedactionPreview> {
  const { data } = await http.get<PrivacyRedactionPreview>(
    `/api/v1/admin/privacy-requests/${requestId}/redaction-preview`,
  )
  return data
}

/** 读取咨询当前公开正文，供打码预览失败时兜底填写。 */
export async function fetchPrivacyPublicText(consultationId: number): Promise<string> {
  const { data } = await http.get<{ question: string }>(
    `/api/v1/public/consultations/${consultationId}`,
  )
  return data.question
}
