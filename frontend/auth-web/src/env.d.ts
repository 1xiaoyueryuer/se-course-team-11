/// <reference types="vite/client" />

declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const component: DefineComponent<Record<string, unknown>, Record<string, unknown>, unknown>
  export default component
}

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string
  readonly VITE_PROXY_TARGET?: string
  readonly VITE_STUDENT_APP_URL?: string
  readonly VITE_UNIT_APP_URL?: string
  readonly VITE_ADMIN_APP_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
