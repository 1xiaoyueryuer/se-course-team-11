<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'

import { toApiError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

const username = ref('')
const password = ref('')
const errorMessage = ref('')
const fieldErrors = ref<Record<string, string>>({})
const submitting = ref(false)

const redirectTarget = computed(() => {
  const target = route.query.redirect
  return typeof target === 'string' && target.startsWith('/') ? target : '/accounts'
})

async function submit(): Promise<void> {
  errorMessage.value = ''
  fieldErrors.value = {}
  if (!username.value || !password.value) {
    errorMessage.value = '请输入用户名与口令'
    return
  }
  submitting.value = true
  try {
    await auth.login(username.value, password.value)
    if (!auth.isAdmin) {
      await auth.logout()
      await ElMessageBox.alert('该账号不是学校管理员，无法进入管理员端。', '无法登录', {
        type: 'warning',
      })
      return
    }
    ElMessage.success('登录成功')
    await router.replace(redirectTarget.value)
  } catch (error) {
    const apiError = toApiError(error)
    errorMessage.value = apiError.message
    fieldErrors.value = apiError.fieldErrors
    password.value = ''
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <el-card class="login-card">
      <template #header>
        <div class="login-header">
          <h2>学校管理员端</h2>
          <p class="muted">校园事务咨询平台 · 仅学校管理员可登录</p>
        </div>
      </template>
      <el-form label-position="top" @submit.prevent="submit">
        <el-form-item label="用户名" :error="fieldErrors.username">
          <el-input v-model="username" autocomplete="username" placeholder="管理员用户名" />
        </el-form-item>
        <el-form-item label="口令" :error="fieldErrors.password">
          <el-input
            v-model="password"
            type="password"
            show-password
            autocomplete="current-password"
            placeholder="口令"
            @keyup.enter="submit"
          />
        </el-form-item>
        <el-alert v-if="errorMessage" :title="errorMessage" type="error" :closable="false" />
        <el-button
          class="login-button"
          type="primary"
          :loading="submitting"
          @click="submit"
        >
          登录
        </el-button>
      </el-form>
      <p class="muted">
        管理员账号由系统预置，本端不提供注册入口；忘记口令需由其他管理员在账号管理中重置。
      </p>
    </el-card>
  </div>
</template>

<style scoped>
.login-page {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
}

.login-card {
  width: 380px;
}

.login-header h2 {
  margin: 0 0 4px;
}

.login-header p {
  margin: 0;
}

.login-button {
  width: 100%;
  margin: 12px 0;
}
</style>
