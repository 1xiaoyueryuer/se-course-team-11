<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'
import { toApiError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

const username = ref('')
const password = ref('')
const errorMessage = ref('')
const submitting = ref(false)

const redirectTarget = computed(() => {
  const t = route.query.redirect
  return typeof t === 'string' && t.startsWith('/') ? t : '/'
})

async function submit() {
  errorMessage.value = ''
  if (!username.value || !password.value) {
    errorMessage.value = '请输入用户名与口令'
    return
  }
  submitting.value = true
  try {
    await auth.login(username.value, password.value)
    ElMessage.success('登录成功')
    await router.replace(redirectTarget.value)
  } catch (error) {
    errorMessage.value = toApiError(error).message
    password.value = ''
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div style="display:flex;align-items:center;justify-content:center;min-height:100vh">
    <el-card style="width:380px">
      <template #header>
        <div style="text-align:center">
          <h2 style="margin:0">校园事务咨询</h2>
          <p class="muted">学生端 · 智能问答</p>
        </div>
      </template>
      <el-form label-position="top" @submit.prevent="submit">
        <el-form-item label="用户名">
          <el-input v-model="username" autocomplete="username" placeholder="学号或用户名" />
        </el-form-item>
        <el-form-item label="口令">
          <el-input v-model="password" type="password" show-password autocomplete="current-password" placeholder="口令" @keyup.enter="submit" />
        </el-form-item>
        <el-alert v-if="errorMessage" :title="errorMessage" type="error" :closable="false" />
        <el-button type="primary" :loading="submitting" style="width:100%;margin-top:12px" @click="submit">
          登录
        </el-button>
      </el-form>
    </el-card>
  </div>
</template>