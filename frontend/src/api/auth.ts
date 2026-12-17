import { apiClient } from "@/api/client";
import type {
  ChangePasswordPayload,
  LoginPayload,
  MessageResponse,
  RegisterPayload,
  Session,
  User,
} from "@/types/api";

export async function registerStudent(payload: RegisterPayload): Promise<Session> {
  const { data } = await apiClient.post<Session>("/auth/register", payload);
  return data;
}

export async function login(payload: LoginPayload): Promise<Session> {
  const { data } = await apiClient.post<Session>("/auth/login", payload);
  return data;
}

export async function fetchCurrentUser(): Promise<User> {
  const { data } = await apiClient.get<User>("/auth/me");
  return data;
}

export async function changePassword(payload: ChangePasswordPayload): Promise<MessageResponse> {
  const { data } = await apiClient.post<MessageResponse>("/auth/password", payload);
  return data;
}
