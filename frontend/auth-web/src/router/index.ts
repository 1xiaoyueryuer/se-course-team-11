import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { title: '统一登录' },
    },
    { path: '/', redirect: { name: 'login' } },
    { path: '/:pathMatch(.*)*', redirect: { name: 'login' } },
  ],
})

router.beforeEach((to) => {
  document.title = `${String(to.meta.title ?? '统一登录')}｜校园事务通`
  return true
})

export default router
