<script setup lang="ts">
import { computed } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

const active = computed(() => route.name as string)

async function handleLogout() {
  await auth.logout()
  router.push({ name: 'login' })
}
</script>

<template>
  <el-container style="height: 100vh">
    <el-aside width="200px" style="background: #fff; border-right: 1px solid #e4e7ed; padding-top: 16px">
      <div style="padding: 0 16px; margin-bottom: 20px">
        <h3 style="margin: 0">校园事务咨询</h3>
        <div class="muted">{{ auth.user?.display_name }}</div>
      </div>
      <el-menu :default-active="active" router>
        <el-menu-item index="chat">💬 智能问答</el-menu-item>
        <el-menu-item index="sources">📋 来源浏览</el-menu-item>
        <el-menu-item index="consult">📝 我要咨询</el-menu-item>
      </el-menu>
      <div style="position: absolute; bottom: 16px; left: 16px">
        <el-button size="small" text @click="handleLogout">退出登录</el-button>
      </div>
    </el-aside>
    <el-main style="padding: 0">
      <router-view />
    </el-main>
  </el-container>
</template>