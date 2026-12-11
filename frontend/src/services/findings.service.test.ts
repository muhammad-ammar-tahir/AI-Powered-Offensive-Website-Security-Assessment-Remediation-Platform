import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'

import { apiClient } from '@/lib/api-client'
import { NotFoundError } from '@/lib/errors'
import { findingsService } from '@/services/findings.service'
import { server } from '../../tests/mocks/server'

vi.mock('@/mocks/demo-data', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/mocks/demo-data')>()
  return { ...actual, isDemo: false }
})

describe('findings.service (MSW)', () => {
  beforeAll(() => {
    apiClient.defaults.baseURL = 'http://localhost/api'
    server.listen({ onUnhandledRequest: 'error' })
  })
  afterEach(() => server.resetHandlers())
  afterAll(() => server.close())

  it('paginates list correctly and throws NotFoundError on 404 getById', async () => {
    const page1 = await findingsService.list({ page: 1, pageSize: 5 })
    const page2 = await findingsService.list({ page: 2, pageSize: 5 })
    expect(page1).toHaveLength(5)
    expect(page2).toHaveLength(5)
    expect(page1[0]?.id).not.toBe(page2[0]?.id)

    await expect(findingsService.getById('FND-MISSING')).rejects.toBeInstanceOf(NotFoundError)
  })
})

