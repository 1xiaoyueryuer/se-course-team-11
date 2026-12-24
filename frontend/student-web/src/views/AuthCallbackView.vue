<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { toApiError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const errorMessage = ref('正在验证登录授权…')
const failed = ref(false)
const authUrl = import.meta.env.VITE_AUTH_APP_URL ?? 'http://127.0.0.1:5176'

function returnToLogin(): void {
  window.location.assign(authUrl)
}

function safeRedirect(): string {
  const target = route.query.redirect
  return typeof target === 'string' && target.startsWith('/') && !target.startsWith('//')
    ? target
    : '/public'
}

onMounted(async () => {
  const code = new URLSearchParams(window.location.hash.slice(1)).get('code')
  window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}`)
  if (typeof code !== 'string' || !code) {
    failed.value = true
    errorMessage.value = '登录跳转已失效，请返回统一入口重新登录。'
    return
  }
  try {
    await auth.acceptHandoff(code)
    await router.replace(safeRedirect())
  } catch (error) {
    auth.reset()
    failed.value = true
    errorMessage.value = toApiError(error).message
  }
})
</script>

<template>
  <main class="callback-page">
    <el-card class="callback-card">
      <span v-if="!failed" class="spinner" />
      <el-result v-if="failed" icon="warning" title="无法完成登录" :sub-title="errorMessage">
        <template #extra>
          <el-button type="primary" @click="returnToLogin">返回统一登录</el-button>
        </template>
      </el-result>
      <p v-else class="status-text">{{ errorMessage }}</p>
    </el-card>
  </main>
</template>

<style scoped>
.callback-page { display: grid; place-items: center; min-height: 100vh; padding: 24px; }
.callback-card { width: min(100%, 540px); }
.spinner { display: block; width: 30px; height: 30px; margin: 8px auto 18px; border: 3px solid #d7e4f5; border-top-color: #3478c8; border-radius: 50%; animation: spin 0.8s linear infinite; }
.spinner + .status-text { margin-top: 0; }
@keyframes spin { to { transform: rotate(360deg); } }
.status-text { color: #667085; text-align: center; }
</style>
