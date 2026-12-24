<script setup lang="ts">
import { onMounted } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()
const authUrl = import.meta.env.VITE_AUTH_APP_URL ?? 'http://127.0.0.1:5176'

onMounted(() => {
  const url = new URL('/login', authUrl)
  const redirect = route.query.redirect
  if (typeof redirect === 'string' && redirect.startsWith('/') && !redirect.startsWith('//')) {
    url.searchParams.set('redirect', redirect)
  }
  window.location.replace(url.toString())
})
</script>

<template>
  <main class="redirect-page">
    <span class="spinner" />
    <p>正在前往校园事务通统一登录入口…</p>
    <a :href="authUrl">如果没有自动跳转，请点击这里</a>
  </main>
</template>

<style scoped>
.redirect-page {
  display: grid;
  justify-items: center;
  gap: 12px;
  padding: 22vh 24px;
  color: #667085;
}
.spinner { width: 32px; height: 32px; border: 3px solid #d7e4f5; border-top-color: #3478c8; border-radius: 50%; animation: spin 0.8s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
a { color: #3478c8; text-decoration: none; }
</style>
