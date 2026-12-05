const TOKEN_KEY = 'aegis_access_token'

let inMemoryToken: string | null = null

export const authService = {
  getAccessToken(): string | null {
    if (inMemoryToken) return inMemoryToken
    if (typeof window !== 'undefined') {
      return window.sessionStorage.getItem(TOKEN_KEY)
    }
    return null
  },

  setAccessToken(token: string, persistInSession = true): void {
    inMemoryToken = token
    if (typeof window !== 'undefined' && persistInSession) {
      window.sessionStorage.setItem(TOKEN_KEY, token)
    }
  },

  logout(): void {
    inMemoryToken = null
    if (typeof window !== 'undefined') {
      window.sessionStorage.removeItem(TOKEN_KEY)
      if (window.location.pathname !== '/login') {
        window.location.assign('/login')
      }
    }
  },
}

