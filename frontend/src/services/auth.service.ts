import { apiClient } from '@/lib/api-client'
import { authSession } from '@/lib/auth-session'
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
  getAccessToken(): string | null {
    return authSession.getAccessToken()
  },

  setAccessToken(token: string | null): void {
    authSession.setAccessToken(token)
  },

  getCurrentUser(): User | null {
    return authSession.getCurrentUser()
  },

  setCurrentUser(user: User | null): void {
    authSession.setCurrentUser(user)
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
      authSession.setAccessToken(demoResponse.accessToken)
      authSession.setCurrentUser(demoResponse.user)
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
    const normalized = normalizeAuthResponse(data)
    authSession.setAccessToken(normalized.accessToken)
    authSession.setCurrentUser(normalized.user)
    return normalized
  },

  async getMe(): Promise<User & { _demo?: true }> {
    if (isDemo) {
      const user = authSession.getCurrentUser() ?? DEMO_USER
      return { ...user, _demo: true }
    }
    const { data } = await apiClient.get<User>('/auth/me')
    authSession.setAccessToken('cookie-session')
    authSession.setCurrentUser(data)
    return data
  },

  async refresh(): Promise<LoginResponse> {
    if (isDemo) {
      const user = authSession.getCurrentUser() ?? DEMO_USER
      const demoResponse: LoginResponse = {
        accessToken: 'demo-session-token',
        user,
        _demo: true,
      }
      authSession.setAccessToken(demoResponse.accessToken)
      authSession.setCurrentUser(demoResponse.user)
      return demoResponse
    }

    const { data } = await apiClient.post<LoginResponse | User>('/auth/refresh')
    const normalized = normalizeAuthResponse(data)
    authSession.setAccessToken(normalized.accessToken)
    authSession.setCurrentUser(normalized.user)
    return normalized
  },

  logout(): void {
    if (isDemo && typeof window !== 'undefined') {
      // demo-only, removed in real mode
      window.localStorage.removeItem(DEMO_USER_STORAGE_KEY)
      window.sessionStorage.removeItem(DEMO_USER_STORAGE_KEY)
    } else if (!isDemo) {
      void apiClient.post('/auth/logout').catch(() => {})
    }
    authSession.clearSession()
  },
}
