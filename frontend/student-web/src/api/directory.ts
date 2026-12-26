/** 目录 API：主题、单位与主题—单位关联（提交表单的下拉数据）。 */

import { http } from '@/api/client'
import type { Page, Topic, TopicUnit, Unit } from '@/types/api'

export async function fetchTopics(params?: {
  page_size?: number
  keyword?: string
}): Promise<Page<Topic>> {
  const { data } = await http.get<Page<Topic>>('/api/v1/topics', {
    params: { ...params, page_size: params?.page_size ?? 100 },
  })
  return data
}

export async function fetchUnits(params?: {
  page_size?: number
  keyword?: string
}): Promise<Page<Unit>> {
  const { data } = await http.get<Page<Unit>>('/api/v1/units', {
    // 目录服务的分页上限是 100；超过上限会返回 422，发起咨询页的单位下拉框就无法加载。
    params: { ...params, page_size: params?.page_size ?? 100 },
  })
  return data
}

export async function fetchTopicUnits(params: {
  topic_id?: number
  unit_id?: number
  include_inactive?: boolean
  page?: number
  page_size?: number
}): Promise<Page<TopicUnit>> {
  const { data } = await http.get<Page<TopicUnit>>('/api/v1/topic-units', {
    params: { ...params, page_size: params.page_size ?? 100 },
  })
  return data
}
