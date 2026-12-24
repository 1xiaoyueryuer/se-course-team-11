<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()

const displayName = computed(() => auth.user?.display_name ?? '管理员')

async function handleLogout(): Promise<void> {
  await auth.logout()
  ElMessage.success('已退出登录')
  await router.replace({ name: 'login' })
}
</script>

<template>
  <el-container class="layout">
    <el-header class="header">
      <div class="brand">校园事务咨询平台 · 学校管理员端</div>
      <el-menu :default-active="$route.name as string" mode="horizontal" router class="menu">
        <el-menu-item index="accounts" :route="{ name: 'accounts' }">账号管理</el-menu-item>
        <el-menu-item index="directory" :route="{ name: 'directory' }">单位与主题</el-menu-item>
        <el-menu-item index="calendar" :route="{ name: 'calendar' }">工作日历与时限</el-menu-item>
        <el-menu-item index="analytics" :route="{ name: 'analytics' }">统计报表</el-menu-item>
        <el-menu-item index="audits" :route="{ name: 'audits' }">变更审计</el-menu-item>
      </el-menu>
      <div class="account">
        <span class="muted">{{ displayName }}</span>
        <el-button link type="primary" @click="handleLogout">退出</el-button>
      </div>
    </el-header>
    <el-main>
      <router-view />
    </el-main>
  </el-container>
</template>

<style scoped>
.layout {
  min-height: 100vh;
}

.header {
  display: flex;
  align-items: center;
  gap: 24px;
  background: #fff;
  border-bottom: 1px solid #e4e7ed;
}

.brand {
  font-weight: 600;
  white-space: nowrap;
}

.menu {
  flex: 1;
  min-width: 0;
  border-bottom: none;
}

.account {
  display: flex;
  align-items: center;
  gap: 12px;
  white-space: nowrap;
}

@media (max-width: 800px) {
  .header {
    height: auto;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 0;
    padding: 12px 14px 0;
  }
  .brand { font-size: 14px; }
  .menu {
    order: 3;
    flex-basis: 100%;
    --el-menu-horizontal-height: 46px;
  }
}
</style>
