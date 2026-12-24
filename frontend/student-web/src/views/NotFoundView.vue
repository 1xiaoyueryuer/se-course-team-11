<script setup lang="ts">
import { ElResult } from 'element-plus'
</script>

<template>
  <div class="page-card" style="margin: 40px auto; max-width: 600px">
    <el-result icon="warning" title="404" sub-title="页面不存在或已被移除。">
      <template #extra>
        <el-button type="primary" @click="$router.replace({ name: 'public' })">回到首页</el-button>
      </template>
    </el-result>
  </div>
</template>