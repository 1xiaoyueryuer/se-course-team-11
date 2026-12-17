/// <reference types="vite/client" />

import "vue-router";
import type { Role } from "./types/api";

declare module "vue-router" {
  interface RouteMeta {
    requiresAuth?: boolean;
    guestOnly?: boolean;
    role?: Role;
  }
}
