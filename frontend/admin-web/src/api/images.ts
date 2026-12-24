/** 管理员图片打码接口：列表、上传遮挡副本与受保护图片加载。 */

import { http, newIdempotencyKey, withIdempotencyKey } from '@/api/client'
import type { AdminConsultationImage, AdminConsultationImages, Page } from '@/types/api'

export interface ImageRedactionResult {
  consultation_id: number
  image: AdminConsultationImage
  publication_action: string
}

export async function listAdminConsultationImages(params: {
  page?: number
  page_size?: number
}): Promise<Page<AdminConsultationImages>> {
  const { data } = await http.get<Page<AdminConsultationImages>>(
    '/api/v1/admin/consultations/images',
    { params },
  )
  return data
}

export async function redactAdminImage(
  consultationId: number,
  imageId: number,
  file: File,
  reason: string,
): Promise<ImageRedactionResult> {
  const form = new FormData()
  form.append('file', file)
  form.append('reason', reason)
  const { data } = await http.post<ImageRedactionResult>(
    `/api/v1/admin/consultations/${consultationId}/images/${imageId}/redact`,
    form,
    { headers: withIdempotencyKey(newIdempotencyKey()) },
  )
  return data
}

export async function loadProtectedImage(url: string): Promise<Blob> {
  const { data } = await http.get<Blob>(url, { responseType: 'blob' })
  return data
}
