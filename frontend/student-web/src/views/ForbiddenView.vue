<script setup lang="ts">
import { ElResult } from 'element-plus'
</script>

<template>
  <div class="page-card" style="margin: 40px auto; max-width: 600px">
    <el-result icon="warning" title="无权访问" sub-title="该账号角色无权访问学生端。">
      <template #extra>
        <el-button type="primary" @click="$router.replace({ name: 'login' })">返回登录</el-button>
      </template>
    </el-result>
  </div>
</template>