import { apiClient } from '@/lib/api-client'
import { authSession } from '@/lib/auth-session'
import type { LoginFormValues } from '@/lib/zod-schemas'
import { DEMO_USER, isDemo } from '@/mocks/demo-data'
import type { User, UserRole } from '@/types/domain'

export type { UserRole }
export type SessionUser = User

export interface LoginResponse {
  accessToken: string
  user: User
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
      const demoResponse: LoginResponse = {
        accessToken: 'demo-session-token',
        user: { ...DEMO_USER, email: payload.email },
      }
      authSession.setAccessToken(demoResponse.accessToken)
      authSession.setCurrentUser(demoResponse.user)
      return demoResponse
    }

    const { data } = await apiClient.post<LoginResponse>('/auth/login', payload)
    authSession.setAccessToken(data.accessToken)
    authSession.setCurrentUser(data.user)
    return data
  },

  async getMe(): Promise<User> {
    if (isDemo) {
      return authSession.getCurrentUser() ?? DEMO_USER
    }
    const { data } = await apiClient.get<User>('/auth/me')
    authSession.setCurrentUser(data)
    return data
  },

  logout(): void {
    authSession.clearSession()
  },
}
