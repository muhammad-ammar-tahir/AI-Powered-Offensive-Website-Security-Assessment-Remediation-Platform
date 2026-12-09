import type { User } from '@/types/domain'

let inMemoryToken: string | null = null
let inMemoryUser: User | null = null

export const authSession = {
  getAccessToken(): string | null {
    return inMemoryToken
  },

  setAccessToken(token: string | null): void {
    inMemoryToken = token
  },

  getCurrentUser(): User | null {
    return inMemoryUser
  },

  setCurrentUser(user: User | null): void {
    inMemoryUser = user
  },

  clearSession(): void {
    inMemoryToken = null
    inMemoryUser = null
    if (typeof window !== 'undefined' && window.location.pathname !== '/login') {
      window.location.assign('/login')
    }
  },
}
