<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import { toApiError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'

const IDENTITY_CATEGORIES = ['本科生', '硕士研究生', '博士研究生'] as const

const auth = useAuthStore()
const user = computed(() => auth.user)

const selectedCategory = ref('')
const saving = ref(false)

watch(
  () => auth.user?.identity_category,
  (value) => {
    selectedCategory.value = value ?? ''
  },
  { immediate: true },
)

const canSave = computed(
  () =>
    selectedCategory.value !== '' &&
    selectedCategory.value !== (auth.user?.identity_category ?? ''),
)

async function save(): Promise<void> {
  if (!canSave.value) {
    return
  }
  saving.value = true
  try {
    await auth.updateProfile(selectedCategory.value)
    ElMessage.success('个人资料已更新')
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
        <div class="category-row">
          <el-select v-model="selectedCategory" style="width: 200px">
            <el-option
              v-for="item in IDENTITY_CATEGORIES"
              :key="item"
              :label="item"
              :value="item"
            />
          </el-select>
          <el-button type="primary" :loading="saving" :disabled="!canSave" @click="save">
            保存
          </el-button>
        </div>
      </el-descriptions-item>
      <el-descriptions-item label="部门">{{ user?.unit_name ?? '未设置' }}</el-descriptions-item>
      <el-descriptions-item label="手机号">{{ user?.phone ?? '未设置' }}</el-descriptions-item>
    </el-descriptions>
  </div>
</template>

<style scoped>
.profile-card {
  max-width: 720px;
}

.category-row {
  display: flex;
  align-items: center;
  gap: 12px;
}
</style>
