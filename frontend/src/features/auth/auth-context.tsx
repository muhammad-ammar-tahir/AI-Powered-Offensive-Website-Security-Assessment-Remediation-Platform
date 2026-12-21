import { createContext, useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'

import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { ForbiddenError, UnauthorizedError } from '@/lib/errors'
import { setRefreshHandler, setUnauthorizedHandler } from '@/lib/api-client'
import type { LoginFormValues } from '@/lib/zod-schemas'
import { isDemo } from '@/mocks/demo-data'
import { authService, readUser } from '@/services/auth.service'
import type { User } from '@/types/domain'

export interface AuthContextValue {
  currentUser: User | null
  isAuthenticated: boolean
  isInitializing: boolean
  isLoggingIn: boolean
  login: (values: LoginFormValues) => Promise<User>
  logout: () => Promise<void>
}

export const AuthContext = createContext<AuthContextValue | null>(null)

interface AuthProviderProps {
  children: ReactNode
}

export function AuthProvider({ children }: AuthProviderProps) {
  const [currentUser, setCurrentUser] = useState<User | null>(() =>
    isDemo ? authService.restoreDemoUser() : null,
  )
  const [isInitializing, setIsInitializing] = useState<boolean>(() => !isDemo)
  const client = useQueryClient()
  const [attempt, setAttempt] = useState(0)
  const [startupError, setStartupError] = useState<Error | null>(null)
  const [isLoggingIn, setIsLoggingIn] = useState(false)

  const clearSession = useCallback(() => {
    client.clear()
    authService.clearDemoUser()
    setCurrentUser(null)
  }, [client])

  useEffect(() => {
    setUnauthorizedHandler(() => {
      clearSession()
      toast.error('Session expired. Sign in again.')
    })
    return () => setUnauthorizedHandler(null)
  }, [clearSession])

  useEffect(() => {
    setRefreshHandler((data) => {
      const user = readUser(data)
      if (currentUser?.id !== user.id || currentUser.role !== user.role) client.clear()
      setCurrentUser(user)
    })
    return () => setRefreshHandler(null)
  }, [client, currentUser])

  useEffect(() => {
    if (isDemo) return
    let active = true
    authService
      .getMe()
      .then((user) => {
        if (active) setCurrentUser(user)
      })
      .catch((error: Error) => {
        if (active && !(error instanceof UnauthorizedError)) setStartupError(error)
      })
      .finally(() => {
        if (active) setIsInitializing(false)
      })
    return () => {
      active = false
    }
  }, [attempt])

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

  const logout = useCallback(async () => {
    try {
      await authService.logout()
    } catch (error) {
      if (!(error instanceof UnauthorizedError)) {
        toast.error('Local data cleared. Server sign-out could not be confirmed.')
      }
    } finally {
      clearSession()
    }
  }, [clearSession])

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

  if (startupError) {
    return (
      <ErrorPanel
        title={
          startupError instanceof ForbiddenError
            ? 'Session access forbidden'
            : 'Cannot reach the server'
        }
        error={startupError}
        onRetry={() => {
          setStartupError(null)
          setIsInitializing(true)
          setAttempt((previous) => previous + 1)
        }}
      />
    )
  }

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
