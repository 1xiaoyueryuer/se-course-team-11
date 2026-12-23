<script setup lang="ts">
import { useRouter } from 'vue-router'

const router = useRouter()
</script>

<template>
  <el-result icon="info" title="页面不存在" sub-title="请从左侧导航进入需要的功能。">
    <template #extra>
      <el-button type="primary" @click="router.replace({ name: 'accounts' })">回到账号管理</el-button>
    </template>
  </el-result>
</template>
