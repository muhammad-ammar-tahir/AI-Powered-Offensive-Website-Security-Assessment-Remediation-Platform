import { http, HttpResponse } from 'msw'
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'

import { apiClient } from '@/lib/api-client'
import {
  ForbiddenError,
  NotFoundError,
  ServerError,
  UnauthorizedError,
  ValidationError,
} from '@/lib/errors'
import { projectsService } from '@/services/projects.service'
import { errorHandlers } from '../../tests/mocks/handlers'
import { server } from '../../tests/mocks/server'

vi.mock('@/mocks/demo-data', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/mocks/demo-data')>()
  return { ...actual, isDemo: false }
})

describe('projects.service (MSW)', () => {
  beforeAll(() => {
    apiClient.defaults.baseURL = 'http://localhost/api'
    server.listen({ onUnhandledFrame: 'error' })
  })
  afterEach(() => server.resetHandlers())
  afterAll(() => server.close())

  it('never infers ownership from a project label or selection', async () => {
    const project = {
      name: 'Fixture',
      url: 'https://fixture.invalid',
      environment: 'staging',
      status: 'active',
      created_at: '2026-01-01T00:00:00Z',
      owner: 'viewer',
    }
    server.use(
      http.get('http://localhost/api/projects', () =>
        HttpResponse.json([
          { ...project, id: 'one', owner_id: 'other' },
          { ...project, id: 'two', owner_id: null },
        ]),
      ),
    )
    const [one, two] = await projectsService.list()
    expect(one.ownerId).toBe('other')
    expect(two.ownerId).toBeUndefined()
  })

  it('lists, gets, creates, and updates projects on 200', async () => {
    const list = await projectsService.list()
    expect(list.length).toBeGreaterThan(0)

    const one = await projectsService.getById('prj-auth-gw')
    expect(one.id).toBe('prj-auth-gw')

    const created = await projectsService.create({
      name: 'New API',
      url: 'https://new.example.internal',
      owner: 'Security',
      environment: 'staging',
    })
    expect(created.id).toBe('prj-created')

    const updated = await projectsService.update('prj-auth-gw', { name: 'Renamed' })
    expect(updated.name).toBe('Renamed')
  })

  it('maps 401, 403, 404, 422, and 500 to typed errors', async () => {
    await expect(projectsService.getById('err-401')).rejects.toBeInstanceOf(UnauthorizedError)
    await expect(projectsService.getById('err-403')).rejects.toBeInstanceOf(ForbiddenError)
    await expect(projectsService.getById('err-404')).rejects.toBeInstanceOf(NotFoundError)
    await expect(projectsService.getById('err-422')).rejects.toBeInstanceOf(ValidationError)
    await expect(projectsService.getById('err-500')).rejects.toBeInstanceOf(ServerError)

    server.use(errorHandlers.forStatus('get', '*/api/projects', 500, 'Down'))
    await expect(projectsService.list()).rejects.toBeInstanceOf(ServerError)

    await expect(
      projectsService.create({
        name: 'err-422',
        url: 'https://bad.example.internal',
        owner: 'Security',
        environment: 'staging',
      }),
    ).rejects.toBeInstanceOf(ValidationError)

    await expect(projectsService.update('err-403', { name: 'x' })).rejects.toBeInstanceOf(
      ForbiddenError,
    )
  })
})
