<script setup lang="ts">
import { computed, onMounted, onUnmounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'

import { useAuthStore } from '@/stores/auth'
import { useMessageStore } from '@/stores/messages'

const auth = useAuthStore()
const messageStore = useMessageStore()
const router = useRouter()
const route = useRoute()

const displayName = computed(() => auth.user?.display_name ?? '同学')
const avatarText = computed(() => displayName.value.slice(0, 1))

function goProfile(): void {
  void router.push({ name: 'profile' })
}

// 详情页归属到对应的一级菜单
const activeMenu = computed(() => {
  if (route.name === 'mine-detail') return 'mine'
  if (route.name === 'public-detail') return 'public'
  if (route.name === 'ai-sources') return 'ai'
  return route.name as string
})

const NAV_ITEMS = [
  { index: 'public', label: '公开大厅' },
  { index: 'ai', label: '智能问答' },
  { index: 'submit', label: '发起咨询' },
  { index: 'mine', label: '我的咨询' },
]

let timer: number | undefined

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
  <el-container class="layout" :class="{ 'layout--chat': route.name === 'ai' }">
    <el-header class="header">
      <div class="brand">校园事务咨询平台 · 学生端</div>
      <el-menu :default-active="activeMenu" mode="horizontal" router class="menu">
        <el-menu-item v-for="item in NAV_ITEMS" :key="item.index" :index="item.index" :route="{ name: item.index }">
          {{ item.label }}
        </el-menu-item>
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
    <el-main class="main" :class="{ 'main--chat': route.name === 'ai' }">
      <router-view />
    </el-main>
  </el-container>
</template>

<style scoped>
.layout {
  min-height: 100vh;
}

.layout--chat {
  height: 100vh;
  height: 100dvh;
  min-height: 0;
  overflow: hidden;
}

.header {
  position: sticky;
  top: 0;
  z-index: 1000;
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

.main {
  padding: 0;
  overflow: hidden;
}

.main--chat {
  flex: 1;
  height: 0;
  min-height: 0;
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
