import { apiClient } from '@/lib/api-client'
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

function normalizeAuthResponse(data: LoginResponse | User): LoginResponse {
  if ('user' in data && data.user) {
    return data
  }
  return {
    accessToken: 'cookie-session',
    user: data as User,
  }
}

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
    return normalizeAuthResponse(data)
  },

  async getMe(): Promise<User & { _demo?: true }> {
    if (isDemo) {
      const user = this.restoreDemoUser() ?? DEMO_USER
      return { ...user, _demo: true }
    }
    const { data } = await apiClient.get<User>('/auth/me')
    return data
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
    await apiClient.post('/auth/logout')
  },
}
