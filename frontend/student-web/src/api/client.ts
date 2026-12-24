/**
 * HTTP 客户端：统一携带访问令牌、解析后端的扁平错误信封。
 *
 * 访问令牌只放 sessionStorage（关闭标签页即失效），不在前端保存口令；令牌失效时清空并交给
 * 路由守卫跳登录页。后端错误信封为 {"code","message","request_id","field_errors"?}。
 */

import axios, { AxiosError, type AxiosInstance } from 'axios'

const TOKEN_KEY = 'se-student-access-token'

export interface ApiError {
  code: string
  message: string
  requestId?: string
  fieldErrors: Record<string, string>
  status: number
}

let onUnauthorized: (() => void) | null = null

export function setUnauthorizedHandler(handler: () => void): void {
  onUnauthorized = handler
}

export const tokenStore = {
  get(): string | null {
    return sessionStorage.getItem(TOKEN_KEY)
  },
  set(token: string): void {
    sessionStorage.setItem(TOKEN_KEY, token)
  },
  clear(): void {
    sessionStorage.removeItem(TOKEN_KEY)
  },
}

export const http: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL ?? '',
  // 问答要走向量召回 + 相关性审核 + 生成，串联多次模型调用，20s 偏短；放宽到 120s。
  timeout: 120000,
})

http.interceptors.request.use((config) => {
  const token = tokenStore.get()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

http.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    if (error.response?.status === 401) {
      tokenStore.clear()
      onUnauthorized?.()
    }
    return Promise.reject(error)
  },
)

export function toApiError(error: unknown): ApiError {
  if (axios.isAxiosError(error)) {
    const status = error.response?.status ?? 0
    const body = error.response?.data as
      | { code?: string; message?: string; request_id?: string; field_errors?: Record<string, string> }
      | undefined
    if (body?.message) {
      return {
        code: body.code ?? 'UNKNOWN',
        message: body.message,
        requestId: body.request_id,
        fieldErrors: body.field_errors ?? {},
        status,
      }
    }
    return {
      code: status === 0 ? 'NETWORK_ERROR' : 'UNKNOWN',
      message: status === 0 ? '无法连接服务，请确认网关已启动' : `请求失败（HTTP ${status}）`,
      fieldErrors: {},
      status,
    }
  }
  return { code: 'UNKNOWN', message: '发生未知错误', fieldErrors: {}, status: 0 }
}

/** 首次提交带幂等键，失败重试时沿用同一个键，避免重复创建。 */
export function newIdempotencyKey(): string {
  const bytes = new Uint8Array(16)
  crypto.getRandomValues(bytes)
  return Array.from(bytes, (value) => value.toString(16).padStart(2, '0')).join('')
}

export function withIdempotencyKey(key: string): Record<string, string> {
  return { 'Idempotency-Key': key }
}