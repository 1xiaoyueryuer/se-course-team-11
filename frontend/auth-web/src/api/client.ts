import axios, { type AxiosInstance } from 'axios'

export interface ApiError {
  code: string
  message: string
  fieldErrors: Record<string, string>
  status: number
}

export const http: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL ?? '',
  timeout: 20000,
})

export function toApiError(error: unknown): ApiError {
  if (axios.isAxiosError(error)) {
    const status = error.response?.status ?? 0
    const body = error.response?.data as
      | { code?: string; message?: string; field_errors?: Record<string, string> }
      | undefined
    if (body?.message) {
      return {
        code: body.code ?? 'UNKNOWN',
        message: body.message,
        fieldErrors: body.field_errors ?? {},
        status,
      }
    }
    return {
      code: status === 0 ? 'NETWORK_ERROR' : 'UNKNOWN',
      message: status === 0 ? '无法连接认证服务，请确认网关已启动' : `请求失败（HTTP ${status}）`,
      fieldErrors: {},
      status,
    }
  }
  return { code: 'UNKNOWN', message: '发生未知错误', fieldErrors: {}, status: 0 }
}
