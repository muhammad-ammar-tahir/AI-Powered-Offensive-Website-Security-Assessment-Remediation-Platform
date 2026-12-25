/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string
  readonly VITE_WS_DEBUG?: string
  readonly VITE_WS_URL?: string
  readonly VITE_DEMO_MODE?: string
  readonly VITE_RELEASE?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}

interface Window {
  __wsState?: number
}
