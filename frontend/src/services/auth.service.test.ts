import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'

import { apiClient } from '@/lib/api-client'
import { UnauthorizedError } from '@/lib/errors'
import { authService } from '@/services/auth.service'
import { server } from '../../tests/mocks/server'

vi.mock('@/mocks/demo-data', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/mocks/demo-data')>()
  return { ...actual, isDemo: false }
})

describe('auth.service (MSW)', () => {
  beforeAll(() => {
    apiClient.defaults.baseURL = 'http://localhost/api'
    server.listen({ onUnhandledRequest: 'error' })
  })
  afterEach(() => server.resetHandlers())
  afterAll(() => server.close())

  it('covers login, getMe, refresh, and logout', async () => {
    const res = await authService.login({
      email: 'elena.vance@aegis.internal',
      password: 'password123',
      rememberDevice: false,
    })
    expect(res.accessToken).toBe('jwt-token-123')
    expect(authService.getAccessToken()).toBe('jwt-token-123')

    const me = await authService.getMe()
    expect(me.role).toBe('head')

    const refreshed = await authService.refresh()
    expect(refreshed.accessToken).toBe('jwt-token-refreshed')
    expect(authService.getAccessToken()).toBe('jwt-token-refreshed')

    authService.logout()
    expect(authService.getAccessToken()).toBeNull()
    expect(authService.getCurrentUser()).toBeNull()
  })

  it('throws UnauthorizedError on 401 login', async () => {
    await expect(
      authService.login({
        email: 'unauth@aegis.internal',
        password: 'password123',
        rememberDevice: false,
      }),
    ).rejects.toBeInstanceOf(UnauthorizedError)
  })
})

