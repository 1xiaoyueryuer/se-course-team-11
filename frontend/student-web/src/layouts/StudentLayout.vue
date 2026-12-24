<script setup lang="ts">
import { computed, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { useAuthStore } from '@/stores/auth'
import { useMessageStore } from '@/stores/messages'

const auth = useAuthStore()
const messageStore = useMessageStore()
const router = useRouter()
let timer: number | undefined

const displayName = computed(() => auth.user?.display_name ?? '同学')
const avatarText = computed(() => displayName.value.slice(0, 1))

function goProfile(): void {
  void router.push({ name: 'profile' })
}

onMounted(() => {
  void messageStore.refreshUnread()
  timer = window.setInterval(() => void messageStore.refreshUnread(), 30000)
})

onUnmounted(() => {
  if (timer !== undefined) window.clearInterval(timer)
})

async function handleLogout(): Promise<void> {
  await auth.logout()
  messageStore.reset()
  ElMessage.success('已退出登录')
  await router.replace({ name: 'login' })
}
</script>

<template>
  <el-container class="layout">
    <el-header class="header">
      <div class="brand">校园事务咨询平台 · 学生端</div>
      <el-menu :default-active="$route.name as string" mode="horizontal" router class="menu">
        <el-menu-item index="public" :route="{ name: 'public' }">公开大厅</el-menu-item>
        <el-menu-item index="ai" :route="{ name: 'ai' }">智能问答</el-menu-item>
        <el-menu-item index="submit" :route="{ name: 'submit' }">发起咨询</el-menu-item>
        <el-menu-item index="mine" :route="{ name: 'mine' }">我的咨询</el-menu-item>
        <el-menu-item index="messages" :route="{ name: 'messages' }">
          <span class="message-entry">
            消息中心
            <el-badge
              :value="messageStore.unread"
              :hidden="messageStore.unread === 0 || messageStore.loadError"
              :max="99"
            />
          </span>
        </el-menu-item>
      </el-menu>
      <div class="account">
        <el-avatar
          class="avatar"
          :size="32"
          role="button"
          tabindex="0"
          title="个人中心"
          aria-label="进入个人中心"
          @click="goProfile"
          @keydown.enter="goProfile"
        >
          {{ avatarText }}
        </el-avatar>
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
  border-bottom: none;
}

.message-entry {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.account {
  display: flex;
  align-items: center;
  gap: 12px;
  white-space: nowrap;
}

.avatar {
  cursor: pointer;
  flex-shrink: 0;
  background: #409eff;
  color: #fff;
  font-weight: 600;
}
</style>
