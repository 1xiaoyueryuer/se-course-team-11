/** 敏感信息提示管理接口（仅学校管理员）。 */

import { http, newIdempotencyKey, withIdempotencyKey } from '@/api/client'
import type { Page, SensitiveFinding } from '@/types/api'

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
