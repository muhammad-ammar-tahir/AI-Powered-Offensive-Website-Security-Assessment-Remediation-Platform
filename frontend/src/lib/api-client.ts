import axios, { type AxiosError, type InternalAxiosRequestConfig } from 'axios'

import { mapHttpError, ServerError } from '@/lib/errors'

const MUTATING_METHODS = new Set(['post', 'put', 'patch', 'delete'])
const AUTH_BYPASS_PATHS = ['/auth/login', '/auth/refresh', '/auth/logout']

interface RetryableRequestConfig extends InternalAxiosRequestConfig {
  _retry?: boolean
}

type UnauthorizedHandler = () => void
let unauthorizedHandler: UnauthorizedHandler | null = null

export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler
}

function readCookie(name: string): string | null {
  if (typeof document === 'undefined') return null
  const prefix = `${name}=`
  const parts = document.cookie.split(';')
  for (const part of parts) {
    const trimmed = part.trim()
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length))
    }
  }
  return null
}

export const apiClient = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api',
  timeout: 30_000,
  withCredentials: true,
  headers: {
    'Content-Type': 'application/json',
  },
})

apiClient.interceptors.request.use((config) => {
  const method = config.method?.toLowerCase() ?? ''
  if (MUTATING_METHODS.has(method)) {
    const csrfToken = readCookie('csrf')
    if (csrfToken) {
      config.headers['X-CSRF-Token'] = csrfToken
    }
  }

  return config
})

let refreshInFlight: Promise<void> | null = null

async function refreshSessionOnce(): Promise<void> {
  if (!refreshInFlight) {
    refreshInFlight = apiClient
      .post('/auth/refresh')
      .then(() => undefined)
      .finally(() => {
        refreshInFlight = null
      })
  }
  return refreshInFlight
}

apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const originalConfig = error.config as RetryableRequestConfig | undefined
    if (error.response) {
      const { status, data } = error.response
      const requestUrl = originalConfig?.url ?? ''
      const isAuthPath = AUTH_BYPASS_PATHS.some((p) => requestUrl.includes(p))

      if (status === 401 && originalConfig && !originalConfig._retry && !isAuthPath) {
        originalConfig._retry = true
        try {
          await refreshSessionOnce()
          return await apiClient(originalConfig)
        } catch {
          unauthorizedHandler?.()
          return Promise.reject(mapHttpError(401, data, error.message))
        }
      }

      if (status === 401) {
        unauthorizedHandler?.()
      }
      return Promise.reject(mapHttpError(status, data, error.message))
    }
    return Promise.reject(new ServerError(503, error.message || 'Network error'))
  },
)
