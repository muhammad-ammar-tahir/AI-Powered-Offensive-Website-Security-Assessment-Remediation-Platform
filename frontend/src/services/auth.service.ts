import { apiClient, resetSessionRequests } from '@/lib/api-client'
import { requireResponse } from '@/lib/errors'
import type { LoginFormValues } from '@/lib/zod-schemas'
import { DEMO_DEVELOPER_USER, DEMO_USER, isDemo } from '@/mocks/demo-data'
import type { User, UserRole } from '@/types/domain'

export type { UserRole }
export type SessionUser = User

const DEMO_USER_STORAGE_KEY = 'aegis_demo_user'

export interface LoginResponse {
  accessToken: string
  user: User
  _demo?: true
}

export function readUser(user: User): User {
  requireResponse(
    typeof user?.id === 'string' &&
      user.id &&
      typeof user.name === 'string' &&
      typeof user.email === 'string' &&
      (user.role === 'head' || user.role === 'developer'),
  )
  return user
}

function normalizeAuthResponse(data: LoginResponse | User): LoginResponse {
  requireResponse(data && typeof data === 'object')
  if ('user' in data) {
    return { ...data, user: readUser(data.user) }
  }
  return {
    accessToken: 'cookie-session',
    user: readUser(data),
  }
}

let identityRequest: Promise<User> | undefined

export const authService = {
  restoreDemoUser(): User | null {
    if (typeof window === 'undefined' || import.meta.env.VITE_DEMO_MODE !== 'true') {
      return null
    }
    const raw =
      window.localStorage.getItem(DEMO_USER_STORAGE_KEY) ??
      window.sessionStorage.getItem(DEMO_USER_STORAGE_KEY)
    if (!raw) return null
    try {
      const parsed = JSON.parse(raw) as User
      if (parsed && (parsed.role === 'head' || parsed.role === 'developer')) {
        return parsed
      }
    } catch {
      return null
    }
    return null
  },

  clearDemoUser(): void {
    if (typeof window !== 'undefined') {
      window.localStorage.removeItem(DEMO_USER_STORAGE_KEY)
      window.sessionStorage.removeItem(DEMO_USER_STORAGE_KEY)
    }
  },

  async login(payload: LoginFormValues): Promise<LoginResponse> {
    if (isDemo) {
      const baseUser =
        payload.email.toLowerCase() === DEMO_DEVELOPER_USER.email.toLowerCase()
          ? DEMO_DEVELOPER_USER
          : { ...DEMO_USER, email: payload.email }
      const demoResponse: LoginResponse = {
        accessToken: 'demo-session-token',
        user: baseUser,
        _demo: true,
      }
      // demo-only, removed in real mode
      if (typeof window !== 'undefined') {
        const target = payload.rememberDevice ? window.localStorage : window.sessionStorage
        const other = payload.rememberDevice ? window.sessionStorage : window.localStorage
        other.removeItem(DEMO_USER_STORAGE_KEY)
        target.setItem(DEMO_USER_STORAGE_KEY, JSON.stringify(demoResponse.user))
      }
      return demoResponse
    }

    const { data } = await apiClient.post<LoginResponse | User>('/auth/login', payload)
    resetSessionRequests()
    return normalizeAuthResponse(data)
  },

  async getMe(): Promise<User & { _demo?: true }> {
    if (isDemo) {
      const user = this.restoreDemoUser() ?? DEMO_USER
      return { ...user, _demo: true }
    }
    identityRequest ??= apiClient
      .get<User>('/auth/me')
      .then(({ data }) => readUser(data))
      .finally(() => {
        identityRequest = undefined
      })
    return identityRequest
  },

  async refresh(): Promise<LoginResponse> {
    if (isDemo) {
      const user = this.restoreDemoUser() ?? DEMO_USER
      return {
        accessToken: 'demo-session-token',
        user,
        _demo: true,
      }
    }

    const { data } = await apiClient.post<LoginResponse | User>('/auth/refresh')
    return normalizeAuthResponse(data)
  },

  async logout(): Promise<void> {
    if (isDemo) {
      this.clearDemoUser()
      return
    }
    // Let a pending rotation finish before reading the logout CSRF cookie.
    await resetSessionRequests()?.catch(() => undefined)
    await apiClient.post('/auth/logout')
  },
}
