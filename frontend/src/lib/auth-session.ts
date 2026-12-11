import type { User } from '@/types/domain'

const DEMO_USER_STORAGE_KEY = 'aegis_demo_user'

let inMemoryToken: string | null = null
let inMemoryUser: User | null = null

function readDemoUserFromStorage(): User | null {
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
}

export const authSession = {
  getAccessToken(): string | null {
    if (inMemoryToken) return inMemoryToken
    if (readDemoUserFromStorage()) {
      return 'demo-session-token'
    }
    return null
  },

  setAccessToken(token: string | null): void {
    inMemoryToken = token
  },

  getCurrentUser(): User | null {
    if (inMemoryUser) return inMemoryUser
    const restored = readDemoUserFromStorage()
    if (restored) {
      inMemoryUser = restored
      return restored
    }
    return null
  },

  setCurrentUser(user: User | null): void {
    inMemoryUser = user
  },

  clearSession(): void {
    inMemoryToken = null
    inMemoryUser = null
    if (typeof window !== 'undefined') {
      window.localStorage.removeItem(DEMO_USER_STORAGE_KEY)
      window.sessionStorage.removeItem(DEMO_USER_STORAGE_KEY)
      if (window.location.pathname !== '/login') {
        window.location.assign('/login')
      }
    }
  },
}
