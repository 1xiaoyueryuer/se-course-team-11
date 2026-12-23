<script setup lang="ts">
import { useRouter } from 'vue-router'

const router = useRouter()
</script>

<template>
  <el-result icon="warning" title="无权访问" sub-title="当前账号不是学校管理员，或账号已被停用。">
    <template #extra>
      <el-button type="primary" @click="router.replace({ name: 'login' })">返回登录页</el-button>
    </template>
  </el-result>
</template>
