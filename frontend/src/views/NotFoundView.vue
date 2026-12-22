<script setup lang="ts">
import { useRouter } from "vue-router";

import { useAuthStore } from "@/stores/auth";
import { homeRouteName } from "@/utils/navigation";

const router = useRouter();
const authStore = useAuthStore();

function goHome(): void {
  if (authStore.isAuthenticated) {
    void router.replace({ name: homeRouteName(authStore.role) });
  } else {
    void router.replace({ name: "login" });
  }
}
</script>

<template>
  <div class="not-found-page">
    <el-result
      icon="warning"
      title="页面不存在"
      sub-title="请检查访问地址，或返回可用的功能页面。"
    >
      <template #extra>
        <el-button type="primary" @click="goHome">
          {{ authStore.isAuthenticated ? "返回首页" : "去登录" }}
        </el-button>
      </template>
    </el-result>
  </div>
</template>

<style scoped>
.not-found-page {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 70vh;
  padding: 24px;
}
</style>
