/** 目录维护接口：单位、主题、主题—单位关联、工作日历、答复时限与目录审计。 */

import { http, newIdempotencyKey, withIdempotencyKey } from '@/api/client'
import type {
  CalendarDay,
  CalendarWindow,
  DeadlineSetting,
  DeadlineSettings,
  DirectoryAudit,
  Page,
  Topic,
  TopicUnit,
  Unit,
} from '@/types/api'

export interface UnitQuery {
  page?: number
  page_size?: number
  kind?: string
  q?: string
  include_inactive?: boolean
}

export interface UnitCreateBody {
  code: string
  name: string
  kind: string
  description?: string | null
  sort_order?: number
  reason: string
}

export interface UnitUpdateBody {
  name?: string
  kind?: string
  description?: string | null
  sort_order?: number
  expected_version: number
  reason: string
}

export interface TopicCreateBody {
  code: string
  name: string
  description?: string | null
  sort_order?: number
  reason: string
}

export interface TopicUpdateBody {
  name?: string
  description?: string | null
  sort_order?: number
  expected_version: number
  reason: string
}

export async function listUnits(query: UnitQuery): Promise<Page<Unit>> {
  const { data } = await http.get<Page<Unit>>('/api/v1/units', { params: query })
  return data
}

export async function createUnit(body: UnitCreateBody): Promise<Unit> {
  const { data } = await http.post<Unit>('/api/v1/units', body, {
    headers: withIdempotencyKey(newIdempotencyKey()),
  })
  return data
}

export async function updateUnit(unitId: number, body: UnitUpdateBody): Promise<Unit> {
  const { data } = await http.patch<Unit>(`/api/v1/units/${unitId}`, body)
  return data
}

export async function setUnitActive(unitId: number, active: boolean, reason: string): Promise<Unit> {
  const action = active ? 'enable' : 'disable'
  const { data } = await http.post<Unit>(`/api/v1/units/${unitId}/${action}`, { reason })
  return data
}

export async function listTopics(query: {
  page?: number
  page_size?: number
  q?: string
  include_inactive?: boolean
}): Promise<Page<Topic>> {
  const { data } = await http.get<Page<Topic>>('/api/v1/topics', { params: query })
  return data
}

export async function createTopic(body: TopicCreateBody): Promise<Topic> {
  const { data } = await http.post<Topic>('/api/v1/topics', body, {
    headers: withIdempotencyKey(newIdempotencyKey()),
  })
  return data
}

export async function updateTopic(topicId: number, body: TopicUpdateBody): Promise<Topic> {
  const { data } = await http.patch<Topic>(`/api/v1/topics/${topicId}`, body)
  return data
}

export async function setTopicActive(
  topicId: number,
  active: boolean,
  reason: string,
): Promise<Topic> {
  const action = active ? 'enable' : 'disable'
  const { data } = await http.post<Topic>(`/api/v1/topics/${topicId}/${action}`, { reason })
  return data
}

export async function listTopicUnits(query: {
  topic_id?: number
  unit_id?: number
  include_inactive?: boolean
  page?: number
  page_size?: number
}): Promise<Page<TopicUnit>> {
  const { data } = await http.get<Page<TopicUnit>>('/api/v1/topic-units', { params: query })
  return data
}

export async function setTopicUnit(body: {
  topic_id: number
  unit_id: number
  is_active: boolean
  reason: string
}): Promise<TopicUnit> {
  const { data } = await http.put<TopicUnit>('/api/v1/topic-units', body, {
    headers: withIdempotencyKey(newIdempotencyKey()),
  })
  return data
}

export async function getCalendar(start: string, end: string): Promise<CalendarWindow> {
  const { data } = await http.get<CalendarWindow>('/api/v1/calendar', { params: { start, end } })
  return data
}

export async function setCalendarDay(
  day: string,
  body: { is_workday: boolean; note?: string | null; reason: string },
): Promise<CalendarDay> {
  const { data } = await http.put<CalendarDay>(`/api/v1/calendar/${day}`, body)
  return data
}

export async function resetCalendarDay(day: string, reason: string): Promise<CalendarDay> {
  const { data } = await http.post<CalendarDay>(`/api/v1/calendar/${day}/reset`, { reason })
  return data
}

export async function getDeadlineSettings(): Promise<DeadlineSettings> {
  const { data } = await http.get<DeadlineSettings>('/api/v1/deadline-settings')
  return data
}

export async function updateDeadlineSettings(body: {
  workdays: number
  effective_from?: string | null
  note?: string | null
  reason: string
}): Promise<DeadlineSetting> {
  const { data } = await http.put<DeadlineSetting>('/api/v1/deadline-settings', body)
  return data
}

export async function listDirectoryAudits(query: {
  page?: number
  page_size?: number
  entity_type?: string
  entity_id?: number
}): Promise<Page<DirectoryAudit>> {
  const { data } = await http.get<Page<DirectoryAudit>>('/api/v1/directory-audits', {
    params: query,
  })
  return data
}
