import { createContext, useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'

import type { LoginFormValues } from '@/lib/zod-schemas'
import { isDemo } from '@/mocks/demo-data'
import { authService } from '@/services/auth.service'
import type { User } from '@/types/domain'

export interface AuthContextValue {
  currentUser: User | null
  isAuthenticated: boolean
  isInitializing: boolean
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
  const [isInitializing, setIsInitializing] = useState<boolean>(() => !isDemo && !authService.getCurrentUser())
  const [isLoggingIn, setIsLoggingIn] = useState(false)

  useEffect(() => {
    if (isDemo || currentUser) {
      return
    }
    let active = true
    authService
      .getMe()
      .then((user) => {
        if (active) setCurrentUser(user)
      })
      .catch(() => {
        if (active) setCurrentUser(null)
      })
      .finally(() => {
        if (active) setIsInitializing(false)
      })
    return () => {
      active = false
    }
  }, [currentUser])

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
      isAuthenticated: Boolean(currentUser),
      isInitializing,
      isLoggingIn,
      login,
      logout,
    }),
    [currentUser, isInitializing, isLoggingIn, login, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
