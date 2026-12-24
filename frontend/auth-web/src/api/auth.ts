import { http } from '@/api/client'

export type Role = 'student' | 'staff' | 'admin'

export interface SelfUser {
  user_id: number
  username: string
  display_name: string
  role: Role
}

export interface LoginResponse {
  access_token: string
  refresh_token: string
  user: SelfUser
}

export interface HandoffResponse {
  code: string
  expires_in: number
}

export async function login(username: string, password: string): Promise<LoginResponse> {
  const { data } = await http.post<LoginResponse>('/api/v1/auth/login', { username, password })
  return data
}

export async function createHandoff(
  accessToken: string,
  targetRole: Role,
): Promise<HandoffResponse> {
  const { data } = await http.post<HandoffResponse>(
    '/api/v1/auth/handoff',
    { target_role: targetRole },
    { headers: { Authorization: `Bearer ${accessToken}` } },
  )
  return data
}

export async function logout(refreshToken: string): Promise<void> {
  await http.post('/api/v1/auth/logout', { refresh_token: refreshToken })
}
