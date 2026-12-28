import axios, { type AxiosError, type InternalAxiosRequestConfig } from 'axios'

import { HttpError, mapHttpError, ServerError, UnauthorizedError } from '@/lib/errors'
import { queryClient } from '@/lib/query-client'
import { queryKeys } from '@/lib/query-keys'
import type { User } from '@/types/domain'

const MUTATING_METHODS = new Set(['post', 'put', 'patch', 'delete'])
const AUTH_PATHS = new Set(['/auth/me', '/auth/login', '/auth/refresh', '/auth/logout'])

// Requests sent with the same cookies share the outcome even if a 401 arrives late.
interface RequestBatch {
  refresh?: Promise<void>
}

let batch: RequestBatch = {}
let session = 0

export function resetSessionRequests() {
  const pending = batch.refresh
  session++
  batch = {}
  return pending
}

interface RetryableRequestConfig extends InternalAxiosRequestConfig {
  _retry?: boolean
  _batch?: RequestBatch
  _session?: number
}

type UnauthorizedHandler = () => void
let refreshHandler: ((user: User) => void) | null = null

export function setRefreshHandler(handler: typeof refreshHandler) {
  refreshHandler = handler
}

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
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api/v1',
  timeout: 30_000,
  withCredentials: true,
  headers: {
    'Content-Type': 'application/json',
  },
})

apiClient.interceptors.request.use((config: RetryableRequestConfig) => {
  config._session = session
  config._batch = batch
  const method = config.method?.toLowerCase() ?? ''
  if (MUTATING_METHODS.has(method)) {
    const csrfToken = readCookie('csrf')
    if (csrfToken) {
      config.headers['X-CSRF-Token'] = csrfToken
    }
  }

  return config
})

function expireSession(version: number) {
  if (version !== session) return
  resetSessionRequests()
  unauthorizedHandler?.()
}

function refreshSessionOnce(group: RequestBatch, version: number) {
  group.refresh ??= apiClient
    .post<User>('/auth/refresh')
    .then(({ data }) => {
      if (version === session) refreshHandler?.(data)
    })
    .catch((error: unknown) => {
      if (error instanceof UnauthorizedError) expireSession(version)
      if (error instanceof HttpError) error.refreshFailed = true
      throw error
    })
    .finally(() => {
      if (batch === group) batch = {}
    })
  return group.refresh
}

apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    if (!error.response) {
      throw new ServerError(503, 'Cannot reach the server. Check your connection and retry.')
    }
    const { status, data } = error.response
    const failure = mapHttpError(status, data, error.message)
    const request = error.config as RetryableRequestConfig | undefined
    // A scoped denial can mean membership was withdrawn or just a forbidden
    // action. Reconcile against the authorized list without expiring the user.
    if (status === 403 && request?._session === session && request.url?.startsWith('/projects/')) {
      void queryClient.invalidateQueries({ queryKey: queryKeys.projects.list(), exact: true })
    }
    if (
      status !== 401 ||
      !request?._batch ||
      request._session !== session ||
      AUTH_PATHS.has(request.url ?? '')
    ) {
      throw failure
    }

    if (request._retry) {
      expireSession(request._session)
      throw failure
    }

    request._retry = true
    await refreshSessionOnce(request._batch, request._session)
    if (request._session !== session) throw failure
    return apiClient(request)
  },
)
