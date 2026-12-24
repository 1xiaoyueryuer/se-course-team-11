/** 路由与守卫：本端只服务学生，未登录或角色不符一律回到登录页。 */

import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

import { setUnauthorizedHandler, tokenStore } from '@/api/client'
import { useAuthStore } from '@/stores/auth'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginRedirectView.vue'),
    meta: { public: true, title: '统一登录' },
  },
  {
    path: '/auth/callback',
    name: 'auth-callback',
    component: () => import('@/views/AuthCallbackView.vue'),
    meta: { public: true, title: '正在进入学生端' },
  },
  {
    path: '/',
    component: () => import('@/layouts/StudentLayout.vue'),
    children: [
      { path: '', redirect: { name: 'public' } },
      {
        path: 'submit',
        name: 'submit',
        component: () => import('@/views/SubmitView.vue'),
        meta: { title: '发起咨询' },
      },
      {
        path: 'mine',
        name: 'mine',
        component: () => import('@/views/MyConsultationsView.vue'),
        meta: { title: '我的咨询' },
      },
      {
        path: 'mine/:id',
        name: 'mine-detail',
        component: () => import('@/views/MyConsultationDetailView.vue'),
        meta: { title: '咨询详情' },
      },
      {
        path: 'public',
        name: 'public',
        component: () => import('@/views/PublicHallView.vue'),
        meta: { title: '公开大厅' },
      },
      {
        path: 'public/:id',
        name: 'public-detail',
        component: () => import('@/views/PublicDetailView.vue'),
        meta: { title: '公开详情' },
      },
      {
        path: 'ai',
        name: 'ai',
        component: () => import('@/views/ChatView.vue'),
        meta: { title: '智能问答' },
      },
      {
        path: 'ai/sources',
        name: 'ai-sources',
        component: () => import('@/views/SourcesView.vue'),
        meta: { title: '来源浏览' },
      },
      {
        path: 'profile',
        name: 'profile',
        component: () => import('@/views/ProfileView.vue'),
        meta: { title: '个人中心' },
      },
      {
        path: 'messages',
        name: 'messages',
        component: () => import('@/views/MessagesView.vue'),
        meta: { title: '消息中心' },
      },
    ],
  },
  {
    path: '/forbidden',
    name: 'forbidden',
    component: () => import('@/views/ForbiddenView.vue'),
    meta: { public: true, title: '无权访问' },
  },
  {
    path: '/:pathMatch(.*)*',
    name: 'not-found',
    component: () => import('@/views/NotFoundView.vue'),
    meta: { public: true, title: '页面不存在' },
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach(async (to) => {
  document.title = to.meta.title ? `${String(to.meta.title)}｜校园事务通` : '校园事务通'
  if (to.meta.public) {
    return true
  }
  const auth = useAuthStore()
  if (!tokenStore.get()) {
    return { name: 'login', query: to.fullPath === '/' ? {} : { redirect: to.fullPath } }
  }
  if (!auth.user) {
    try {
      await auth.loadMe()
    } catch {
      auth.reset()
      return { name: 'login' }
    }
  }
  if (!auth.isStudent) {
    return { name: 'forbidden' }
  }
  return true
})

setUnauthorizedHandler(() => {
  const auth = useAuthStore()
  auth.reset()
  if (router.currentRoute.value.name !== 'login') {
    void router.push({ name: 'login' })
  }
})

export default router
