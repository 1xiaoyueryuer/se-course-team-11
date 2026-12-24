import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { setUnauthorizedHandler, tokenStore } from '@/api/client'
import { useAuthStore } from '@/stores/auth'

const routes: RouteRecordRaw[] = [
  { path: '/login', name: 'login', component: () => import('@/views/LoginRedirectView.vue'), meta: { public: true, title: '统一登录' } },
  { path: '/auth/callback', name: 'auth-callback', component: () => import('@/views/AuthCallbackView.vue'), meta: { public: true, title: '正在进入单位端' } },
  {
    path: '/',
    component: () => import('@/layouts/UnitLayout.vue'),
    children: [
      { path: '', redirect: { name: 'workbench' } },
      { path: 'workbench', name: 'workbench', component: () => import('@/views/WorkbenchView.vue'), meta: { title: '工作台' } },
      { path: 'workbench/:id', name: 'workbench-detail', component: () => import('@/views/WorkbenchDetailView.vue'), meta: { title: '咨询详情' } },
      { path: 'messages', name: 'messages', component: () => import('@/views/MessagesView.vue'), meta: { title: '消息中心' } },
    ],
  },
  { path: '/forbidden', name: 'forbidden', component: () => import('@/views/ForbiddenView.vue'), meta: { public: true, title: '无权访问' } },
  { path: '/:pathMatch(.*)*', name: 'not-found', component: () => import('@/views/NotFoundView.vue'), meta: { public: true, title: '页面不存在' } },
]

const router = createRouter({ history: createWebHistory(), routes })

router.beforeEach(async (to) => {
  document.title = to.meta.title ? `${String(to.meta.title)}｜校园事务通` : '校园事务通'
  if (to.meta.public) return true
  const auth = useAuthStore()
  if (!tokenStore.get()) return { name: 'login', query: to.fullPath === '/' ? {} : { redirect: to.fullPath } }
  if (!auth.user) {
    try { await auth.loadMe() } catch { auth.reset(); return { name: 'login' } }
  }
  if (!auth.isStaff) return { name: 'forbidden' }
  return true
})

setUnauthorizedHandler(() => {
  const auth = useAuthStore()
  auth.reset()
  if (router.currentRoute.value.name !== 'login') void router.push({ name: 'login' })
})

export default router
