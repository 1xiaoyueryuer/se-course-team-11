/** 路由与守卫：学生端，未登录或非学生角色回到登录页。 */

import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

import { setUnauthorizedHandler, tokenStore } from '@/api/client'
import { useAuthStore } from '@/stores/auth'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { public: true, title: '学生登录' },
  },
  {
    path: '/',
    component: () => import('@/layouts/StudentLayout.vue'),
    children: [
      { path: '', redirect: { name: 'chat' } },
      {
        path: 'chat',
        name: 'chat',
        component: () => import('@/views/ChatView.vue'),
        meta: { title: '智能问答' },
      },
      {
        path: 'sources',
        name: 'sources',
        component: () => import('@/views/SourcesView.vue'),
        meta: { title: '来源浏览' },
      },
      {
        path: 'consult',
        name: 'consult',
        component: () => import('@/views/ConsultView.vue'),
        meta: { title: '我要咨询' },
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

const router = createRouter({ history: createWebHistory(), routes })

router.beforeEach(async (to) => {
  document.title = to.meta.title ? `${String(to.meta.title)}｜校园事务咨询` : '校园事务咨询'
  if (to.meta.public) return true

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