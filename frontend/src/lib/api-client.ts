import axios, { type AxiosError } from 'axios'

import { authSession } from '@/lib/auth-session'
import { mapHttpError, ServerError } from '@/lib/errors'

const MUTATING_METHODS = new Set(['post', 'put', 'patch', 'delete'])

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
  const token = authSession.getAccessToken()
  if (token && token !== 'cookie-session') {
    config.headers.Authorization = `Bearer ${token}`
  }

  const method = config.method?.toLowerCase() ?? ''
  if (MUTATING_METHODS.has(method)) {
    const csrfToken = readCookie('csrf')
    if (csrfToken) {
      config.headers['X-CSRF-Token'] = csrfToken
    }
  }

  return config
})

apiClient.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    if (error.response) {
      const { status, data } = error.response
      if (status === 401) {
        authSession.clearSession()
      }
      return Promise.reject(mapHttpError(status, data, error.message))
    }
    return Promise.reject(new ServerError(503, error.message || 'Network error'))
  },
)
