import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'

import { apiClient } from '@/lib/api-client'
import { NotFoundError, ValidationError } from '@/lib/errors'
import { scansService } from '@/services/scans.service'
import { server } from '../../tests/mocks/server'

vi.mock('@/mocks/demo-data', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/mocks/demo-data')>()
  return { ...actual, isDemo: false }
})

describe('scans.service (MSW)', () => {
  beforeAll(() => {
    apiClient.defaults.baseURL = 'http://localhost/api'
    server.listen({ onUnhandledRequest: 'error' })
  })
  afterEach(() => server.resetHandlers())
  afterAll(() => server.close())

  it('throws ValidationError if assessmentConfig is missing on start', async () => {
    await expect(
      scansService.start({ projectId: 'prj-auth-gw', assessmentConfig: null }),
    ).rejects.toBeInstanceOf(ValidationError)
  })

  it('throws NotFoundError on 404 from getById', async () => {
    await expect(scansService.getById('scn-missing')).rejects.toBeInstanceOf(NotFoundError)
  })
})

