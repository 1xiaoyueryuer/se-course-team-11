/** 登录态：访问令牌放 sessionStorage，刷新令牌只放内存；角色以服务端返回为准。 */

import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import * as authApi from '@/api/auth'
import { tokenStore } from '@/api/client'
import type { SelfUser } from '@/types/api'

export const useAuthStore = defineStore('auth', () => {
  const user = ref<SelfUser | null>(null)
  const refreshToken = ref<string | null>(null)
  const isStudent = computed(() => user.value?.role === 'student')

  async function login(username: string, password: string): Promise<void> {
    const result = await authApi.login(username, password)
    acceptTokens(result)
  }

  async function acceptHandoff(code: string): Promise<void> {
    const result = await authApi.exchangeHandoff(code)
    if (result.user.role !== 'student') {
      throw new Error('该登录授权不属于学生端')
    }
    acceptTokens(result)
  }

  function acceptTokens(result: Awaited<ReturnType<typeof authApi.login>>): void {
    tokenStore.set(result.access_token)
    refreshToken.value = result.refresh_token
    user.value = result.user
  }

  async function loadMe(): Promise<void> {
    user.value = await authApi.fetchMe()
  }

  async function updateProfile(identityCategory: string): Promise<void> {
    user.value = await authApi.updateProfile(identityCategory)
  }

  async function logout(): Promise<void> {
    try {
      if (refreshToken.value) {
        await authApi.logout(refreshToken.value)
      }
    } catch {
      // 注销失败也要清空本地登录态
    } finally {
      tokenStore.clear()
      refreshToken.value = null
      user.value = null
    }
  }

  function reset(): void {
    tokenStore.clear()
    refreshToken.value = null
    user.value = null
  }

  return { user, isStudent, login, acceptHandoff, loadMe, updateProfile, logout, reset }
})
