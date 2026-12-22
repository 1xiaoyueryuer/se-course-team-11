<script setup lang="ts">
import ChangePasswordForm from "@/components/ChangePasswordForm.vue";
import { useAuthStore } from "@/stores/auth";

const authStore = useAuthStore();
</script>

<template>
  <section class="page-section">
    <header class="page-header">
      <div>
        <h1 class="page-title">个人资料</h1>
        <p class="page-subtitle">查看本人账号信息，并修改登录密码。</p>
      </div>
    </header>

    <div class="content-card profile-card">
      <h2 class="section-title">账号信息</h2>
      <el-descriptions v-if="authStore.user" :column="1" border>
        <el-descriptions-item label="学号">
          {{ authStore.user.username }}
        </el-descriptions-item>
        <el-descriptions-item label="姓名">
          {{ authStore.user.display_name || "未填写" }}
        </el-descriptions-item>
        <el-descriptions-item label="手机号">
          {{ authStore.user.phone }}
        </el-descriptions-item>
        <el-descriptions-item label="账号角色">学生</el-descriptions-item>
      </el-descriptions>
      <el-skeleton v-else animated :rows="4" />
      <p class="section-hint">S1 阶段学号和手机号只读；如需修改请联系课程管理员。</p>
    </div>

    <div class="content-card profile-card">
      <h2 class="section-title">修改密码</h2>
      <p class="section-hint">修改成功后，后续登录请使用新密码。</p>
      <ChangePasswordForm />
    </div>
  </section>
</template>

<style scoped>
.profile-card {
  max-width: 760px;
  margin-bottom: 16px;
}

.section-title {
  margin: 0 0 14px;
  color: #303133;
  font-size: 16px;
}

.section-hint {
  margin: 12px 0 0;
  color: #909399;
  font-size: 12px;
  line-height: 1.6;
}

.profile-card .section-hint:first-of-type {
  margin-top: 0;
  margin-bottom: 12px;
}
</style>
