import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { renderToStaticMarkup } from 'react-dom/server'
import { afterAll, afterEach, beforeAll, expect, it, vi } from 'vitest'

import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { apiClient } from '@/lib/api-client'
import { ServerError, ValidationError } from '@/lib/errors'
import { auditService } from './audit.service'
import { authService } from './auth.service'
import { projectsService } from './projects.service'
import { scansService } from './scans.service'

vi.mock('@/mocks/demo-data', async (original) => ({
  ...(await original<typeof import('@/mocks/demo-data')>()),
  isDemo: false,
}))

const server = setupServer()
const base = 'http://localhost/api/v1'
const originalBase = apiClient.defaults.baseURL
beforeAll(() => {
  apiClient.defaults.baseURL = base
  server.listen({ onUnhandledFrame: 'error' })
})
afterEach(() => {
  server.resetHandlers()
  vi.unstubAllGlobals()
})
afterAll(() => {
  apiClient.defaults.baseURL = originalBase
  server.close()
})

const id = crypto.randomUUID()
const stamp = '2026-01-01T00:00:00Z'
const user = { id, email: 'user@example.test', name: 'Fixture', role: 'developer' }
const project = {
  id,
  name: 'Example',
  url: 'https://example.test',
  environment: 'staging',
  status: 'paused',
  owner_id: id,
  scope_summary: 'Fixture scope',
  created_at: stamp,
  last_scan_at: null,
  description: null,
  updated_at: stamp,
}

it('accepts cookie-session UserResponse and sends the camelCase login body', async () => {
  const body = { email: user.email, rememberDevice: true, password: crypto.randomUUID() }
  let sent: unknown
  server.use(
    http.post(base + '/auth/login', async ({ request }) => {
      sent = await request.json()
      return HttpResponse.json(user)
    }),
  )
  expect((await authService.login(body)).user).toEqual(user)
  expect(sent).toEqual(body)
})

it('reads every project page and maps snake_case fields', async () => {
  const pages: number[] = []
  const other = crypto.randomUUID()
  server.use(
    http.get(base + '/projects', ({ request }) => {
      const page = Number(new URL(request.url).searchParams.get('page') ?? 1)
      pages.push(page)
      return HttpResponse.json({
        items: [{ ...project, id: page === 1 ? id : other }],
        page,
        page_size: 1,
        total: 2,
      })
    }),
  )
  const projects = await projectsService.list()
  expect(pages).toEqual([1, 2])
  expect(projects.map((p) => p.id)).toEqual([id, other])
  expect(projects[0]).toMatchObject({
    createdAt: stamp,
    lastScanAt: null,
    scopeSummary: 'Fixture scope',
    owner: id,
    status: 'paused',
  })
})

it('follows audit cursors without assigning a role absent from AuditLogResponse', async () => {
  const cursors: (string | null)[] = []
  server.use(
    http.get(base + '/audit-logs', ({ request }) => {
      const cursor = new URL(request.url).searchParams.get('cursor')
      cursors.push(cursor)
      return HttpResponse.json({
        items: [
          {
            id: crypto.randomUUID(),
            timestamp: stamp,
            actor_id: id,
            actor_email: user.email,
            action: 'login',
            target: 'fixture',
            ip: '127.0.0.1',
            result: 'success',
            details: null,
            hash_chain: 'fixture',
          },
        ],
        next_cursor: cursor ? null : 'next+/=',
      })
    }),
  )
  const logs = await auditService.list()
  expect(cursors).toEqual([null, 'next+/='])
  expect(logs).toHaveLength(2)
  expect(logs[1].actor).toMatchObject({ id, email: user.email })
  expect(logs[1].actor.role).not.toBe('head')
})

it('maps scan event IDs and a nullable cursor, preserving literal log text', async () => {
  const message = '<b>fixture</b>'
  const event = {
    event_id: crypto.randomUUID(),
    job_id: id,
    scanner: 'fixture',
    timestamp: stamp,
    level: 'info',
    message,
  }
  server.use(
    http.get(base + '/scans/' + id, () =>
      HttpResponse.json({ events: [event], next_cursor: null }),
    ),
  )
  expect(await scansService.getEventsPage(id)).toMatchObject({
    events: [{ event_id: event.event_id, jobId: id, created_at: stamp, message }],
    nextCursor: null,
  })
})

it('sends CSRF only on writes and keeps scan configuration fields camelCase', async () => {
  const csrf = crypto.randomUUID()
  vi.stubGlobal('document', { cookie: 'csrf=' + csrf })
  const headers: (string | null)[] = []
  const path = base + '/projects/' + id + '/scan-config'
  const config = {
    depth: 'blackbox',
    profile: 'passive',
    modules: ['fixture'],
    concurrency: 2,
    durationSeconds: 600,
    rateLimit: 10,
  } as const
  const body = { ...config, modules: [...config.modules] }
  const response = {
    ...body,
    project_id: id,
    id: crypto.randomUUID(),
    created_at: stamp,
    updated_at: stamp,
  }
  let sent: unknown
  server.use(
    http.get(path, ({ request }) => {
      headers.push(request.headers.get('X-CSRF-Token'))
      return HttpResponse.json(response)
    }),
    http.put(path, async ({ request }) => {
      headers.push(request.headers.get('X-CSRF-Token'))
      sent = await request.json()
      return HttpResponse.json(response)
    }),
  )
  const saved = await projectsService.getAssessmentConfig(id)
  expect(saved).toMatchObject(body)
  await projectsService.saveScanConfig(id, saved ?? body)
  expect(headers).toEqual([null, csrf])
  expect(sent).toEqual(body)
})

it.each([
  ['/auth/me', { ...user, role: null }, () => authService.getMe()],
  ['/projects/' + id, { ...project, created_at: null }, () => projectsService.getById(id)],
  ['/projects', { items: null }, () => projectsService.list()],
  [
    '/projects/' + id + '/scope',
    { project_id: id, approved: 'false' },
    () => projectsService.getScope(id),
  ],
  [
    '/projects/' + id + '/scan-config',
    { depth: 'deep' },
    () => projectsService.getAssessmentConfig(id),
  ],
  ['/scans', { items: [{ id }] }, () => scansService.list()],
] as const)('rejects malformed success at %s', async (path, data, load) => {
  server.use(http.get(base + path, () => HttpResponse.json(data)))
  const error = await load().catch((err: unknown) => err)
  expect(error).toBeInstanceOf(ServerError)
  expect(error).toMatchObject({ status: 502 })
})

it.each([
  [401, 'UnauthorizedError'],
  [403, 'ForbiddenError'],
  [404, 'NotFoundError'],
] as const)('preserves FastAPI %i detail', async (status, name) => {
  server.use(
    http.get(base + '/auth/me', () => HttpResponse.json({ detail: 'Fixture detail' }, { status })),
  )
  await expect(authService.getMe()).rejects.toMatchObject({
    name,
    status,
    message: 'Fixture detail',
  })
})

it('maps nested 422 locations and renders server messages as plain text without input', async () => {
  const msg = '<strong>invalid</strong>'
  server.use(
    http.get(base + '/projects', () =>
      HttpResponse.json(
        {
          detail: [
            { loc: ['body', 'modules', 0], msg, input: 'omit-me', type: 'string_type' },
            { loc: ['query', 'page_size'], msg: 'Too large', type: 'less_than_equal' },
          ],
        },
        { status: 422 },
      ),
    ),
  )
  const error = await projectsService.list().catch((err: unknown) => err)
  expect(error).toBeInstanceOf(ValidationError)
  expect(error).toMatchObject({ fields: { 'modules.0': [msg], page_size: ['Too large'] } })
  const html = renderToStaticMarkup(<ErrorPanel error={error} onRetry={() => {}} />)
  expect(html).toContain('&lt;strong&gt;invalid&lt;/strong&gt;')
  expect(html).not.toContain('<strong>')
  expect(html).not.toContain('omit-me')
})

it('distinguishes an absent stored config from an unknown project', async () => {
  const path = base + '/projects/' + id + '/scan-config'
  server.use(
    http.get(path, () =>
      HttpResponse.json({ detail: 'Scan configuration not found for project' }, { status: 404 }),
    ),
  )
  await expect(projectsService.getAssessmentConfig(id)).resolves.toBeNull()
  server.use(
    http.get(path, () => HttpResponse.json({ detail: 'Project not found' }, { status: 404 })),
  )
  await expect(projectsService.getAssessmentConfig(id)).rejects.toMatchObject({ status: 404 })
})

it('posts only ScopeValidateOptions and reads the structured validation error', async () => {
  let sent: unknown
  server.use(
    http.post(base + '/projects/' + id + '/scope/validate', async ({ request }) => {
      sent = await request.json()
      return HttpResponse.json(
        { detail: { message: 'Scope validation failed', errors: ['Fixture issue'] } },
        { status: 422 },
      )
    }),
  )
  await expect(
    projectsService.validateScope(id, {
      domains: ['fixture.test'],
      ports: [443],
      cidrs: [],
      paths: [],
    }),
  ).rejects.toMatchObject({
    status: 422,
    message: 'Scope validation failed',
    fields: { _root: ['Fixture issue'] },
  })
  expect(sent).toEqual({ allow_private: false })
})

it('rejects a repeated scan event cursor instead of returning duplicate history', async () => {
  let calls = 0
  server.use(
    http.get(base + '/scans/' + id, () => {
      calls++
      return HttpResponse.json({ events: [], next_cursor: 'repeated' })
    }),
  )
  await expect(scansService.getEvents(id)).rejects.toMatchObject({ status: 502 })
  expect(calls).toBe(2)
})

it('approves only the saved scope revision and surfaces a conflict without retrying', async () => {
  const path = base + '/projects/' + id + '/scope'
  const draft = { domains: ['fixture.test'], ports: [443], cidrs: [], paths: ['/'] }
  const approvals: unknown[] = []
  server.use(
    http.put(path, () =>
      HttpResponse.json({ ...draft, project_id: id, revision: 7, approved: false }),
    ),
    http.post(path + '/approve', async ({ request }) => {
      approvals.push(await request.json())
      return HttpResponse.json({ detail: 'Scope changed' }, { status: 409 })
    }),
  )
  await expect(projectsService.approveScope(id, draft)).rejects.toMatchObject({ status: 409 })
  expect(approvals).toEqual([{ allow_private: false, expected_revision: 7 }])
})
