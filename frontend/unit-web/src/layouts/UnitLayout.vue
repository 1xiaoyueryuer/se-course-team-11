<script setup lang="ts">
import { computed, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { useMessageStore } from '@/stores/messages'

const auth = useAuthStore()
const messageStore = useMessageStore()
const router = useRouter()
const route = useRoute()
let timer: number | undefined
const displayName = computed(() => auth.user?.display_name ?? '经办人')
const activeMenu = computed(() =>
  route.name === 'workbench-detail' ? 'workbench' : String(route.name ?? ''),
)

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
  <a class="skip-link" href="#main-content">跳到主要内容</a>
  <el-container class="layout">
    <el-header class="header" aria-label="页面顶部">
      <div class="brand">校园事务咨询平台 · 单位端</div>
      <nav class="menu" aria-label="主导航">
        <router-link
          class="menu-link"
          :class="{ active: activeMenu === 'workbench' }"
          :aria-current="activeMenu === 'workbench' ? 'page' : undefined"
          :to="{ name: 'workbench' }"
        >
          工作台
        </router-link>
        <router-link
          class="menu-link"
          :class="{ active: activeMenu === 'messages' }"
          :aria-current="activeMenu === 'messages' ? 'page' : undefined"
          :to="{ name: 'messages' }"
        >
          <span class="message-entry">
            消息中心
            <el-badge
              :value="messageStore.unread"
              :hidden="messageStore.unread === 0 || messageStore.loadError"
              :max="99"
            />
          </span>
        </router-link>
      </nav>
      <div class="account">
        <span class="muted">{{ displayName }}｜{{ auth.user?.unit_name ?? '-' }}</span>
        <el-button link type="primary" @click="handleLogout">退出</el-button>
      </div>
    </el-header>
    <el-main id="main-content" tabindex="-1">
      <router-view />
    </el-main>
  </el-container>
</template>

<style scoped>
.skip-link {
  position: fixed;
  top: -64px;
  left: 12px;
  z-index: 3000;
  padding: 8px 12px;
  border-radius: 4px;
  background: #1d4ed8;
  color: #fff;
  text-decoration: none;
}

.skip-link:focus {
  top: 8px;
}

.layout {
  min-height: 100vh;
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
  display: flex;
  flex: 1;
  min-width: 0;
  align-items: center;
  gap: 22px;
}

.menu-link {
  display: inline-flex;
  align-items: center;
  height: 60px;
  border-bottom: 2px solid transparent;
  color: #303133;
  text-decoration: none;
  white-space: nowrap;
}

.menu-link:hover {
  color: #1d4ed8;
}

.menu-link.active {
  border-bottom-color: #1d4ed8;
  color: #1d4ed8;
  font-weight: 600;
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

@media (max-width: 768px) {
  .header {
    height: auto;
    flex-wrap: wrap;
    gap: 4px 10px;
    padding: 10px 12px 0;
  }

  .brand {
    font-size: 14px;
  }

  .account {
    flex: 1;
    justify-content: flex-end;
    gap: 8px;
    font-size: 12px;
  }

  .menu {
    order: 3;
    flex-basis: 100%;
    overflow-x: auto;
    gap: 18px;
    scrollbar-width: none;
  }

  .menu::-webkit-scrollbar {
    display: none;
  }

  .menu-link {
    height: 44px;
    flex-shrink: 0;
  }
}
</style>
