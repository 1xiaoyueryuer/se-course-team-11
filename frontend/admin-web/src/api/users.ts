/** 账号维护接口（仅管理员）。写操作都要求原因，创建与重置口令由后端校验强度。 */

import { http, newIdempotencyKey, withIdempotencyKey } from '@/api/client'
import type { AdminUser, AdminUserDetail, Page, UserAudit } from '@/types/api'

export interface UserQuery {
  page?: number
  page_size?: number
  role?: string
  is_active?: boolean
  q?: string
}

export interface UserCreateBody {
  username: string
  password: string
  display_name: string
  role: string
  student_no?: string | null
  identity_category?: string | null
  unit_id?: number | null
  unit_code?: string | null
  unit_name?: string | null
  phone?: string | null
  reason: string
}

export interface UserUpdateBody {
  display_name?: string
  student_no?: string | null
  identity_category?: string | null
  unit_id?: number | null
  unit_code?: string | null
  unit_name?: string | null
  phone?: string | null
  reason: string
}

export async function listUsers(query: UserQuery): Promise<Page<AdminUser>> {
  const { data } = await http.get<Page<AdminUser>>('/api/v1/admin/users', { params: query })
  return data
}

/** 读取全部经办人员（含已停用，供管理员处置台展示姓名；分派下拉只使用启用且有单位者）。 */
export async function listAllStaff(): Promise<AdminUser[]> {
  const items: AdminUser[] = []
  let page = 1
  while (true) {
    const result = await listUsers({ role: 'staff', page, page_size: 100 })
    items.push(...result.items)
    if (items.length >= result.total || result.items.length === 0) return items
    page += 1
  }
}

export async function getUser(userId: number): Promise<AdminUserDetail> {
  const { data } = await http.get<AdminUserDetail>(`/api/v1/admin/users/${userId}`)
  return data
}

export async function createUser(body: UserCreateBody): Promise<AdminUserDetail> {
  const { data } = await http.post<AdminUserDetail>('/api/v1/admin/users', body, {
    headers: withIdempotencyKey(newIdempotencyKey()),
  })
  return data
}

export async function updateUser(userId: number, body: UserUpdateBody): Promise<AdminUserDetail> {
  const { data } = await http.patch<AdminUserDetail>(`/api/v1/admin/users/${userId}`, body)
  return data
}

export async function setUserActive(
  userId: number,
  active: boolean,
  reason: string,
): Promise<AdminUserDetail> {
  const action = active ? 'enable' : 'disable'
  const { data } = await http.post<AdminUserDetail>(`/api/v1/admin/users/${userId}/${action}`, {
    reason,
  })
  return data
}

export async function resetUserPassword(
  userId: number,
  password: string,
  reason: string,
): Promise<AdminUserDetail> {
  const { data } = await http.post<AdminUserDetail>(
    `/api/v1/admin/users/${userId}/reset-password`,
    { password, reason },
  )
  return data
}

export async function listUserAudits(userId: number, page = 1, pageSize = 20): Promise<Page<UserAudit>> {
  const { data } = await http.get<Page<UserAudit>>(`/api/v1/admin/users/${userId}/audits`, {
    params: { page, page_size: pageSize },
  })
  return data
}
