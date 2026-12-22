import { createRouter, createWebHistory, type RouteRecordRaw } from "vue-router";

import StaffLayout from "@/layouts/StaffLayout.vue";
import StudentLayout from "@/layouts/StudentLayout.vue";
import { useAuthStore } from "@/stores/auth";
import { homeRouteName } from "@/utils/navigation";

const routes: RouteRecordRaw[] = [
  {
    path: "/",
    redirect: { name: "login" },
  },
  {
    path: "/login",
    name: "login",
    component: () => import("@/views/auth/LoginView.vue"),
    meta: { guestOnly: true },
  },
  {
    path: "/register",
    name: "register",
    component: () => import("@/views/auth/RegisterView.vue"),
    meta: { guestOnly: true },
  },
  {
    path: "/student",
    component: StudentLayout,
    meta: { requiresAuth: true, role: "student" },
    children: [
      {
        path: "",
        redirect: { name: "student-tickets" },
      },
      {
        path: "tickets",
        name: "student-tickets",
        component: () => import("@/views/student/TicketSquareView.vue"),
      },
      {
        path: "tickets/new",
        name: "student-ticket-create",
        component: () => import("@/views/student/TicketCreateView.vue"),
      },
      {
        path: "tickets/:id",
        name: "student-ticket-detail",
        component: () => import("@/views/student/TicketDetailView.vue"),
      },
      {
        path: "questions/:id",
        name: "student-question-detail",
        component: () => import("@/views/student/QuestionDetailView.vue"),
      },
      {
        path: "mine",
        name: "student-mine",
        component: () => import("@/views/student/MyTicketsView.vue"),
      },
      {
        path: "profile",
        name: "student-profile",
        component: () => import("@/views/student/ProfileView.vue"),
      },
    ],
  },
  {
    path: "/staff",
    component: StaffLayout,
    meta: { requiresAuth: true, role: "staff" },
    children: [
      {
        path: "",
        redirect: { name: "staff-tickets" },
      },
      {
        path: "tickets",
        name: "staff-tickets",
        component: () => import("@/views/staff/StaffTicketListView.vue"),
      },
      {
        path: "tickets/:id",
        name: "staff-ticket-detail",
        component: () => import("@/views/staff/StaffTicketDetailView.vue"),
      },
      {
        path: "profile",
        name: "staff-profile",
        component: () => import("@/views/staff/StaffProfileView.vue"),
      },
    ],
  },
  {
    path: "/:pathMatch(.*)*",
    name: "not-found",
    component: () => import("@/views/NotFoundView.vue"),
  },
];

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
  scrollBehavior: () => ({ top: 0 }),
});

router.beforeEach(async (to) => {
  const authStore = useAuthStore();

  if (!authStore.initialized) {
    await authStore.restoreSession();
  }

  if (to.meta.guestOnly && authStore.isAuthenticated) {
    return { name: homeRouteName(authStore.role) };
  }

  if (to.meta.requiresAuth && !authStore.isAuthenticated) {
    return { name: "login", query: { redirect: to.fullPath } };
  }

  if (to.meta.role && authStore.role !== to.meta.role) {
    return { name: homeRouteName(authStore.role) };
  }

  return true;
});

export default router;
