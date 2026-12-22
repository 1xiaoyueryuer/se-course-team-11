<script setup lang="ts">
import { useRouter, RouterLink, RouterView } from "vue-router";
import { ElMessageBox } from "element-plus";

import { useAuthStore } from "@/stores/auth";

const router = useRouter();
const authStore = useAuthStore();

const navItems = [
  { label: "问题广场", name: "student-tickets" },
  { label: "我要提问", name: "student-ticket-create" },
  { label: "我的提问", name: "student-mine" },
  { label: "意见通问答库", name: "student-knowledge" },
  { label: "个人资料", name: "student-profile" },
];

async function logout(): Promise<void> {
  try {
    await ElMessageBox.confirm("确定退出当前账号吗？", "退出登录", {
      type: "warning",
      confirmButtonText: "退出",
      cancelButtonText: "取消",
    });
  } catch {
    return;
  }
  authStore.logout();
  await router.replace({ name: "login" });
}
</script>

<template>
  <div class="app-shell">
    <aside class="app-sidebar">
      <RouterLink class="brand sidebar-brand" :to="{ name: 'student-tickets' }">
        <span class="brand-mark">答</span>
        <span class="brand-text">校园事务咨询</span>
      </RouterLink>
      <nav class="side-nav" aria-label="学生端导航">
        <RouterLink
          v-for="item in navItems"
          :key="item.name"
          :to="{ name: item.name }"
          class="nav-link"
          active-class="active"
        >
          {{ item.label }}
        </RouterLink>
      </nav>
      <div class="sidebar-footer">
        <div class="user-area">
          <span class="user-badge">学生</span>
          <span class="user-name">{{ authStore.displayName }}</span>
        </div>
        <el-button text class="logout-button" @click="logout">退出登录</el-button>
      </div>
    </aside>
    <div class="app-content">
      <main class="app-main">
        <div class="page-container">
          <RouterView />
        </div>
      </main>
    </div>
  </div>
</template>
