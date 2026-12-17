import axios, { type AxiosError } from "axios";

import type { ApiErrorBody } from "@/types/api";

export const ACCESS_TOKEN_KEY = "se_course_access_token";

const baseURL = import.meta.env.VITE_API_BASE_URL || "/api/v1";

export const apiClient = axios.create({
  baseURL,
  timeout: 20000,
});

let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

export function getStoredToken(): string | null {
  return localStorage.getItem(ACCESS_TOKEN_KEY);
}

export function storeToken(token: string): void {
  localStorage.setItem(ACCESS_TOKEN_KEY, token);
}

export function clearStoredToken(): void {
  localStorage.removeItem(ACCESS_TOKEN_KEY);
}

apiClient.interceptors.request.use((config) => {
  const token = getStoredToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error: AxiosError<ApiErrorBody>) => {
    const status = error.response?.status;
    const code = error.response?.data?.error?.code;
    const url = error.config?.url ?? "";
    const isAuthAttempt = url.includes("/auth/login") || url.includes("/auth/register");

    if (
      !isAuthAttempt &&
      (status === 401 || (status === 403 && code === "ACCOUNT_DISABLED"))
    ) {
      clearStoredToken();
      unauthorizedHandler?.();
    }
    return Promise.reject(error);
  },
);

export function apiErrorStatus(error: unknown): number | undefined {
  return axios.isAxiosError(error) ? error.response?.status : undefined;
}

export function apiErrorCode(error: unknown): string | undefined {
  if (!axios.isAxiosError<ApiErrorBody>(error)) {
    return undefined;
  }
  return error.response?.data?.error?.code;
}

export function apiErrorMessage(error: unknown, fallback = "请求失败，请稍后重试"): string {
  if (axios.isAxiosError<ApiErrorBody>(error)) {
    const message = error.response?.data?.error?.message;
    if (message) {
      return message;
    }
    if (error.code === "ECONNABORTED") {
      return "请求超时，请稍后重试";
    }
    if (!error.response) {
      return "无法连接服务器，请检查网络或后端服务";
    }
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return fallback;
}
