import { createContext, useCallback, useMemo, useState, type ReactNode } from 'react'

import type { LoginFormValues } from '@/lib/zod-schemas'
import { authService } from '@/services/auth.service'
import type { User } from '@/types/domain'

export interface AuthContextValue {
  currentUser: User | null
  isAuthenticated: boolean
  isLoggingIn: boolean
  login: (values: LoginFormValues) => Promise<User>
  logout: () => void
}

export const AuthContext = createContext<AuthContextValue | null>(null)

interface AuthProviderProps {
  children: ReactNode
}

export function AuthProvider({ children }: AuthProviderProps) {
  const [currentUser, setCurrentUser] = useState<User | null>(() => authService.getCurrentUser())
  const [isLoggingIn, setIsLoggingIn] = useState(false)

  const login = useCallback(async (values: LoginFormValues): Promise<User> => {
    setIsLoggingIn(true)
    try {
      const response = await authService.login(values)
      setCurrentUser(response.user)
      return response.user
    } finally {
      setIsLoggingIn(false)
    }
  }, [])

  const logout = useCallback(() => {
    setCurrentUser(null)
    authService.logout()
  }, [])

  const value = useMemo<AuthContextValue>(
    () => ({
      currentUser,
      isAuthenticated: Boolean(currentUser && authService.getAccessToken()),
      isLoggingIn,
      login,
      logout,
    }),
    [currentUser, isLoggingIn, login, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
