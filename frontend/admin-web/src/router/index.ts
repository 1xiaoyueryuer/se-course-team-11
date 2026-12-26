/** 路由与守卫：本端只服务学校管理员，未登录或角色不符一律回到登录页。 */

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
    meta: { public: true, title: '正在进入管理员端' },
  },
  {
    path: '/',
    component: () => import('@/layouts/AdminLayout.vue'),
    children: [
      { path: '', redirect: { name: 'accounts' } },
      {
        path: 'consultations',
        name: 'consultations',
        component: () => import('@/views/ConsultationsView.vue'),
        meta: { title: '咨询处置' },
      },
      {
        path: 'consultations/:id',
        name: 'consultation-detail',
        component: () => import('@/views/ConsultationDetailView.vue'),
        meta: { title: '咨询详情' },
      },
      {
        path: 'faq-approvals',
        name: 'faq-approvals',
        component: () => import('@/views/FaqApprovalsView.vue'),
        meta: { title: '常见问题审批' },
      },
      {
        path: 'accounts',
        name: 'accounts',
        component: () => import('@/views/AccountsView.vue'),
        meta: { title: '账号管理' },
      },
      {
        path: 'directory',
        name: 'directory',
        component: () => import('@/views/DirectoryView.vue'),
        meta: { title: '单位与主题' },
      },
      {
        path: 'calendar',
        name: 'calendar',
        component: () => import('@/views/CalendarView.vue'),
        meta: { title: '工作日历与时限' },
      },
      {
        path: 'analytics',
        name: 'analytics',
        component: () => import('@/views/AnalyticsView.vue'),
        meta: { title: '统计报表' },
      },
      {
        path: 'audits',
        name: 'audits',
        component: () => import('@/views/AuditsView.vue'),
        meta: { title: '变更审计' },
      },
      {
        path: 'sensitive-findings',
        name: 'sensitive-findings',
        component: () => import('@/views/SensitiveFindingsView.vue'),
        meta: { title: '敏感信息提示' },
      },
      {
        path: 'image-redaction',
        redirect: { name: 'sensitive-findings', query: { tab: 'image' } },
      },
      {
        path: 'privacy-requests',
        redirect: { name: 'sensitive-findings', query: { tab: 'privacy' } },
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
  if (!auth.isAdmin) {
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
