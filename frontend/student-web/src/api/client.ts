/**
 * HTTP 客户端：统一携带访问令牌、解析后端的扁平错误信封。
 *
 * 访问令牌与刷新令牌放 sessionStorage（按标签页隔离，关闭标签页即失效），不在前端保存口令。
 * 访问令牌过期（401）时用刷新令牌调用 /api/v1/auth/refresh 自动续期并重试原请求；刷新失败或
 * 账号失效时清空令牌并交给路由守卫跳登录页。后端错误信封为
 * {"code","message","request_id","field_errors"?}。
 */

import axios, { AxiosError, type AxiosInstance, type InternalAxiosRequestConfig } from 'axios'

const TOKEN_KEY = 'se-student-access-token'
const REFRESH_TOKEN_KEY = 'se-student-refresh-token'

export interface ApiError {
  code: string
  message: string
  requestId?: string
  fieldErrors: Record<string, string>
  status: number
}

interface RefreshedTokens {
  access_token: string
  refresh_token: string
}

type RetriableConfig = InternalAxiosRequestConfig & { _retry?: boolean }

let onUnauthorized: (() => void) | null = null
let refreshPromise: Promise<string> | null = null
let sessionExpired = false

export function setUnauthorizedHandler(handler: () => void): void {
  onUnauthorized = handler
}

export const tokenStore = {
  get(): string | null {
    return sessionStorage.getItem(TOKEN_KEY)
  },
  getRefresh(): string | null {
    return sessionStorage.getItem(REFRESH_TOKEN_KEY)
  },
  setTokens(accessToken: string, refreshToken: string): void {
    sessionStorage.setItem(TOKEN_KEY, accessToken)
    sessionStorage.setItem(REFRESH_TOKEN_KEY, refreshToken)
    sessionExpired = false
  },
  clear(): void {
    sessionStorage.removeItem(TOKEN_KEY)
    sessionStorage.removeItem(REFRESH_TOKEN_KEY)
  },
}

export const http: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL ?? '',
  // 问答要走向量召回 + 相关性审核 + 生成，串联多次模型调用，20s 偏短；放宽到 120s。
  timeout: 120000,
})

const refreshClient: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL ?? '',
  timeout: 20000,
})

const REFRESH_EXEMPT_PATHS = [
  '/api/v1/auth/login',
  '/api/v1/auth/logout',
  '/api/v1/auth/refresh',
  '/api/v1/auth/handoff/exchange',
]

function isRefreshExempt(config: RetriableConfig): boolean {
  const url = config.url ?? ''
  return REFRESH_EXEMPT_PATHS.some((path) => url.includes(path))
}

function expireSession(): void {
  if (sessionExpired) {
    return
  }
  sessionExpired = true
  tokenStore.clear()
  onUnauthorized?.()
}

async function refreshAccessToken(): Promise<string> {
  const refreshToken = tokenStore.getRefresh()
  if (!refreshToken) {
    throw new Error('缺少刷新令牌')
  }
  const { data } = await refreshClient.post<RefreshedTokens>('/api/v1/auth/refresh', {
    refresh_token: refreshToken,
  })
  tokenStore.setTokens(data.access_token, data.refresh_token)
  return data.access_token
}

http.interceptors.request.use((config) => {
  const token = tokenStore.get()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

http.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const original = error.config as RetriableConfig | undefined
    if (error.response?.status === 401 && original && !isRefreshExempt(original)) {
      if (!original._retry && tokenStore.getRefresh()) {
        original._retry = true
        try {
          if (!refreshPromise) {
            refreshPromise = refreshAccessToken().finally(() => {
              refreshPromise = null
            })
          }
          const accessToken = await refreshPromise
          original.headers.set('Authorization', `Bearer ${accessToken}`)
          return http(original)
        } catch (refreshError) {
          expireSession()
          return Promise.reject(refreshError)
        }
      }
      expireSession()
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