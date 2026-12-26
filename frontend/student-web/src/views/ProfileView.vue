<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { toApiError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'

const PHONE_PATTERN = /^[0-9+\- ]{6,20}$/

const auth = useAuthStore()
const user = computed(() => auth.user)

const phoneDialogVisible = ref(false)
const originalPhone = ref('')
const newPhone = ref('')
const confirmPhone = ref('')
const showErrors = ref(false)
const saving = ref(false)

const hasCurrentPhone = computed(() => Boolean(auth.user?.phone))

const originalError = computed(() => {
  if (!hasCurrentPhone.value) {
    return ''
  }
  const value = originalPhone.value.trim()
  if (!value) {
    return '请输入原始号码'
  }
  return value === auth.user?.phone ? '' : '原始号码与当前手机号不一致'
})

const newPhoneError = computed(() => {
  const value = newPhone.value.trim()
  if (!value) {
    return '请输入更改后的手机号'
  }
  if (!PHONE_PATTERN.test(value)) {
    return '手机号应为 6—20 位数字、+、- 或空格'
  }
  if (hasCurrentPhone.value && value === auth.user?.phone) {
    return '更改号码不能与原始号码相同'
  }
  return ''
})

const confirmPhoneError = computed(() => {
  const value = confirmPhone.value.trim()
  if (!value) {
    return '请再次输入更改后的手机号'
  }
  return value === newPhone.value.trim() ? '' : '两次输入的手机号不一致'
})

const canSubmit = computed(
  () => !originalError.value && !newPhoneError.value && !confirmPhoneError.value,
)

function openPhoneDialog(): void {
  originalPhone.value = auth.user?.phone ?? ''
  newPhone.value = ''
  confirmPhone.value = ''
  showErrors.value = false
  saving.value = false
  phoneDialogVisible.value = true
}

async function submitPhoneChange(): Promise<void> {
  showErrors.value = true
  if (!canSubmit.value) {
    return
  }
  saving.value = true
  try {
    await auth.updateProfile(newPhone.value.trim())
    phoneDialogVisible.value = false
    ElMessage.success('手机号已修改')
  } catch (error) {
    ElMessage.error(toApiError(error).message)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="page-card profile-card">
    <h2>个人中心</h2>
    <el-descriptions :column="1" border>
      <el-descriptions-item label="用户名">{{ user?.username ?? '-' }}</el-descriptions-item>
      <el-descriptions-item label="账号">{{ user?.student_no ?? '未设置' }}</el-descriptions-item>
      <el-descriptions-item label="身份类别">
        {{ user?.identity_category ?? '未设置' }}
      </el-descriptions-item>
      <el-descriptions-item label="部门">{{ user?.unit_name ?? '未设置' }}</el-descriptions-item>
      <el-descriptions-item label="手机号">
        <div class="phone-row">
          <span class="phone-value">{{ user?.phone ?? '未设置' }}</span>
          <el-button type="primary" link @click="openPhoneDialog">修改</el-button>
        </div>
      </el-descriptions-item>
    </el-descriptions>

    <el-dialog v-model="phoneDialogVisible" title="修改手机号" width="480px">
      <el-form label-position="top">
        <el-form-item label="原始号码" required :error="showErrors ? originalError : ''">
          <el-input
            v-model="originalPhone"
            :disabled="!hasCurrentPhone"
            maxlength="20"
            :placeholder="hasCurrentPhone ? '请输入原始号码' : '当前未设置手机号'"
            @blur="showErrors = true"
          />
        </el-form-item>
        <el-form-item label="更改号码" required :error="showErrors ? newPhoneError : ''">
          <el-input
            v-model="newPhone"
            maxlength="20"
            placeholder="请输入更改后的手机号"
            @blur="showErrors = true"
          />
        </el-form-item>
        <el-form-item label="再输一次" required :error="showErrors ? confirmPhoneError : ''">
          <el-input
            v-model="confirmPhone"
            maxlength="20"
            placeholder="请再次输入更改后的手机号"
            @blur="showErrors = true"
            @keyup.enter="submitPhoneChange"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="phoneDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitPhoneChange">
          确认修改
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.profile-card {
  max-width: 720px;
}

.phone-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  width: 100%;
}

.phone-value {
  min-width: 120px;
}
</style>
