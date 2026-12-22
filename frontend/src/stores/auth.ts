import { computed, ref } from "vue";
import { defineStore } from "pinia";

import {
  changePassword as changePasswordApi,
  fetchCurrentUser,
  login as loginApi,
  registerStudent,
} from "@/api/auth";
import { clearStoredToken, getStoredToken, storeToken } from "@/api/client";
import type {
  ChangePasswordPayload,
  LoginPayload,
  RegisterPayload,
  Role,
  Session,
  User,
} from "@/types/api";

export const useAuthStore = defineStore("auth", () => {
  const token = ref<string | null>(getStoredToken());
  const user = ref<User | null>(null);
  const initialized = ref(false);

  const isAuthenticated = computed(() => Boolean(token.value));
  const role = computed<Role | null>(() => user.value?.role ?? null);
  const displayName = computed(
    () => user.value?.display_name || user.value?.username || "未命名用户",
  );

  function applySession(session: Session): void {
    token.value = session.access_token;
    user.value = session.user;
    storeToken(session.access_token);
  }

  function clearSession(): void {
    token.value = null;
    user.value = null;
    clearStoredToken();
    initialized.value = true;
  }

  async function login(payload: LoginPayload): Promise<User> {
    const session = await loginApi(payload);
    applySession(session);
    initialized.value = true;
    return session.user;
  }

  async function register(payload: RegisterPayload): Promise<User> {
    const session = await registerStudent(payload);
    applySession(session);
    initialized.value = true;
    return session.user;
  }

  async function restoreSession(): Promise<void> {
    if (initialized.value) {
      return;
    }
    if (!token.value) {
      initialized.value = true;
      return;
    }
    try {
      user.value = await fetchCurrentUser();
    } catch {
      clearSession();
    } finally {
      initialized.value = true;
    }
  }

  function logout(): void {
    clearSession();
  }

  async function changePassword(payload: ChangePasswordPayload): Promise<string> {
    const response = await changePasswordApi(payload);
    return response.message;
  }

  return {
    token,
    user,
    initialized,
    isAuthenticated,
    role,
    displayName,
    login,
    register,
    restoreSession,
    logout,
    changePassword,
    clearSession,
  };
});
