<script setup lang="ts">
import ChangePasswordForm from "@/components/ChangePasswordForm.vue";
import { useAuthStore } from "@/stores/auth";

const authStore = useAuthStore();
</script>

<template>
  <section class="page-section">
    <header class="page-header">
      <div>
        <h1 class="page-title">单位资料</h1>
        <p class="page-subtitle">查看本单位账号信息，并修改登录密码。</p>
      </div>
    </header>

    <div class="content-card profile-card">
      <h2 class="section-title">单位账号</h2>
      <el-descriptions v-if="authStore.user" :column="1" border>
        <el-descriptions-item label="单位名称">
          {{ authStore.user.unit?.name || "—" }}
        </el-descriptions-item>
        <el-descriptions-item label="单位编码">
          {{ authStore.user.unit?.code || "—" }}
        </el-descriptions-item>
        <el-descriptions-item label="联系人">
          {{ authStore.user.display_name || "未填写" }}
        </el-descriptions-item>
        <el-descriptions-item label="登录账号">
          {{ authStore.user.username }}
        </el-descriptions-item>
      </el-descriptions>
      <el-skeleton v-else animated :rows="4" />
      <p class="section-hint">单位名称、编码与联系人由种子数据或管理员维护，S1 不提供自助修改。</p>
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
</style>
