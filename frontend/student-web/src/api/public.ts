/** 公开厅 API */

import { http } from '@/api/client'
import type { Page, PublicConsultation } from '@/types/api'

export async function fetchPublicConsultations(params: {
  page?: number
  page_size?: number
  tab?: 'all' | 'faq'
  keyword?: string
  type?: string
  topic_id?: number
  unit_id?: number
}): Promise<Page<PublicConsultation>> {
  const { data } = await http.get<Page<PublicConsultation>>('/api/v1/public/consultations', {
    params,
  })
  return data
}

export async function fetchPublicConsultation(id: number): Promise<PublicConsultation> {
  const { data } = await http.get<PublicConsultation>(`/api/v1/public/consultations/${id}`)
  return data
}
