/** 身份与权限接口：本端只用到登录、当前用户与注销。 */

import { http } from '@/api/client'
import type { LoginResponse, SelfUser } from '@/types/api'

export async function login(username: string, password: string): Promise<LoginResponse> {
  const { data } = await http.post<LoginResponse>('/api/v1/auth/login', { username, password })
  return data
}

export async function exchangeHandoff(code: string): Promise<LoginResponse> {
  const { data } = await http.post<LoginResponse>('/api/v1/auth/handoff/exchange', {
    code,
    target_role: 'student',
  })
  return data
}

export async function fetchMe(): Promise<SelfUser> {
  const { data } = await http.get<SelfUser>('/api/v1/auth/me')
  return data
}

export async function updateProfile(identityCategory: string): Promise<SelfUser> {
  const { data } = await http.patch<SelfUser>('/api/v1/auth/me', {
    identity_category: identityCategory,
  })
  return data
}

export async function logout(refreshToken: string): Promise<void> {
  await http.post('/api/v1/auth/logout', { refresh_token: refreshToken })
}
