<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useRoute } from 'vue-router'

import { createHandoff, login, logout, type Role } from '@/api/auth'
import { toApiError } from '@/api/client'

const route = useRoute()
const username = ref('')
const password = ref('')
const errorMessage = ref('')
const fieldErrors = ref<Record<string, string>>({})
const submitting = ref(false)

const roleLabels: Record<Role, string> = {
  student: '学生',
  staff: '单位经办人',
  admin: '学校管理员',
}

const targetApps: Record<Role, { url: string; defaultPath: string }> = {
  student: {
    url: import.meta.env.VITE_STUDENT_APP_URL ?? 'http://127.0.0.1:5173',
    defaultPath: '/public',
  },
  staff: {
    url: import.meta.env.VITE_UNIT_APP_URL ?? 'http://127.0.0.1:5174',
    defaultPath: '/workbench',
  },
  admin: {
    url: import.meta.env.VITE_ADMIN_APP_URL ?? 'http://127.0.0.1:5175',
    defaultPath: '/accounts',
  },
}

const requestedPath = computed(() => {
  const value = route.query.redirect
  return typeof value === 'string' && value.startsWith('/') && !value.startsWith('//')
    ? value
    : null
})

function buildCallbackUrl(role: Role, code: string): string {
  const target = targetApps[role]
  const url = new URL('/auth/callback', target.url)
  url.searchParams.set('redirect', requestedPath.value ?? target.defaultPath)
  url.hash = new URLSearchParams({ code }).toString()
  return url.toString()
}

async function submit(): Promise<void> {
  errorMessage.value = ''
  fieldErrors.value = {}
  if (!username.value || !password.value) {
    errorMessage.value = '请输入用户名与口令'
    return
  }
  submitting.value = true
  let refreshToken: string | null = null
  try {
    const result = await login(username.value, password.value)
    refreshToken = result.refresh_token
    const handoff = await createHandoff(result.access_token, result.user.role)
    const callbackUrl = buildCallbackUrl(result.user.role, handoff.code)
    try {
      await logout(refreshToken)
    } catch {
      // 交接令牌已经独立签发，门户刷新令牌注销失败不阻断本次跳转。
    }
    window.location.assign(callbackUrl)
  } catch (error) {
    if (refreshToken) {
      try {
        await logout(refreshToken)
      } catch {
        // 登录失败后不保留门户刚创建的刷新令牌。
      }
    }
    const apiError = toApiError(error)
    errorMessage.value = apiError.message
    fieldErrors.value = apiError.fieldErrors
    password.value = ''
    ElMessage.error(apiError.message)
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <main class="login-page">
    <section class="brand-panel">
      <div class="brand-mark">通</div>
      <p class="eyebrow">CAMPUS SERVICE HUB</p>
      <h1>校园事务通</h1>
      <p class="brand-copy">一个入口，自动进入与你身份匹配的工作台。</p>
      <div class="role-list">
        <span v-for="label in roleLabels" :key="label">{{ label }}</span>
      </div>
    </section>

    <section class="form-panel">
      <div class="form-wrap">
        <p class="eyebrow accent">统一认证服务</p>
        <h2>登录校园事务通</h2>
        <p class="subtitle">系统会根据账号角色自动跳转到对应工作台</p>

        <el-form label-position="top" @submit.prevent="submit">
          <el-form-item label="账号" :error="fieldErrors.username">
            <el-input
              v-model="username"
              size="large"
              autocomplete="username"
              placeholder="请输入账号"
            />
          </el-form-item>
          <el-form-item label="密码" :error="fieldErrors.password">
            <el-input
              v-model="password"
              size="large"
              type="password"
              show-password
              autocomplete="current-password"
              placeholder="请输入密码"
              @keyup.enter="submit"
            />
          </el-form-item>
          <el-alert v-if="errorMessage" :title="errorMessage" type="error" :closable="false" />
          <el-button class="submit-button" type="primary" size="large" :loading="submitting" @click="submit">
            登录并进入工作台
          </el-button>
        </el-form>
        <p class="hint">账号由学校统一导入，系统不提供自助注册。</p>
      </div>
    </section>
  </main>
</template>

<style scoped>
.login-page {
  min-height: 100vh;
  display: grid;
  grid-template-columns: minmax(320px, 0.9fr) minmax(420px, 1.1fr);
  background: #f3f6fb;
}

.brand-panel {
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 72px clamp(36px, 8vw, 120px);
  color: #fff;
  background: linear-gradient(145deg, #173b73 0%, #2468a8 58%, #2d8a9b 100%);
}

.brand-mark {
  display: grid;
  place-items: center;
  width: 56px;
  height: 56px;
  margin-bottom: 32px;
  border: 1px solid rgb(255 255 255 / 45%);
  border-radius: 18px;
  background: rgb(255 255 255 / 12%);
  font-size: 28px;
  font-weight: 700;
}

.eyebrow {
  margin: 0 0 12px;
  color: rgb(255 255 255 / 70%);
  font-size: 12px;
  letter-spacing: 0.16em;
}

.accent {
  color: #2474c5;
}

h1,
h2 {
  margin: 0;
  color: inherit;
  font-weight: 650;
  letter-spacing: -0.03em;
}

h1 {
  font-size: clamp(36px, 5vw, 64px);
}

h2 {
  color: #172033;
  font-size: 34px;
}

.brand-copy {
  max-width: 300px;
  margin: 18px 0 0;
  color: rgb(255 255 255 / 78%);
  font-size: 16px;
  line-height: 1.8;
}

.role-list {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 42px;
}

.role-list span {
  padding: 8px 12px;
  border: 1px solid rgb(255 255 255 / 24%);
  border-radius: 999px;
  background: rgb(255 255 255 / 10%);
  color: rgb(255 255 255 / 84%);
  font-size: 13px;
}

.form-panel {
  display: grid;
  place-items: center;
  padding: 48px 28px;
  background: #fff;
}

.form-wrap {
  width: min(100%, 430px);
}

.subtitle {
  margin: 12px 0 34px;
  color: #5f6b7d;
  line-height: 1.6;
}

.submit-button {
  width: 100%;
  margin-top: 20px;
}

.hint {
  margin-top: 22px;
  color: #5f6b7d;
  font-size: 13px;
  text-align: center;
}

@media (max-width: 780px) {
  .login-page {
    display: block;
  }

  .brand-panel {
    min-height: 300px;
    padding: 40px 28px;
  }

  .brand-mark {
    width: 46px;
    height: 46px;
    margin-bottom: 22px;
  }

  h1 {
    font-size: 38px;
  }

  .role-list {
    margin-top: 24px;
  }

  .form-panel {
    min-height: calc(100vh - 300px);
    padding: 44px 24px;
  }
}
</style>
