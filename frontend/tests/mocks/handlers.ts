import { http, HttpResponse } from 'msw'

import {
  DEMO_AI_CONFIG,
  DEMO_AUDIT_LOGS,
  DEMO_FINDINGS,
  DEMO_PROJECTS,
  DEMO_REPORTS,
  DEMO_SCAN_JOBS,
  DEMO_USER,
} from '@/mocks/demo-data'

function statusResponse(status: number, message: string) {
  if (status === 422) {
    return HttpResponse.json({ message, fields: { name: ['Invalid value'] } }, { status: 422 })
  }
  return HttpResponse.json({ message }, { status })
}

export const handlers = [
  // Auth
  http.post('*/api/auth/login', async ({ request }) => {
    const body = (await request.json()) as { email?: string; password?: string }
    if (body.email === 'unauth@aegis.internal') {
      return statusResponse(401, 'Invalid credentials')
    }
    return HttpResponse.json({ accessToken: 'jwt-token-123', user: DEMO_USER }, { status: 200 })
  }),
  http.get('*/api/auth/me', () => HttpResponse.json(DEMO_USER, { status: 200 })),
  http.post('*/api/auth/refresh', () =>
    HttpResponse.json({ accessToken: 'jwt-token-refreshed', user: DEMO_USER }, { status: 200 }),
  ),
  http.post('*/api/auth/logout', () => HttpResponse.json({ detail: 'Logged out' }, { status: 200 })),

  // Projects
  http.get('*/api/projects', () => HttpResponse.json(DEMO_PROJECTS, { status: 200 })),
  http.get('*/api/projects/:projectId', ({ params }) => {
    const id = String(params.projectId)
    if (id === 'err-401') return statusResponse(401, 'Unauthorized')
    if (id === 'err-403') return statusResponse(403, 'Forbidden')
    if (id === 'err-404') return statusResponse(404, 'Project not found')
    if (id === 'err-422') return statusResponse(422, 'Validation error')
    if (id === 'err-500') return statusResponse(500, 'Server failure')
    const found = DEMO_PROJECTS.find((p) => p.id === id)
    return found ? HttpResponse.json(found, { status: 200 }) : statusResponse(404, 'Not found')
  }),
  http.post('*/api/projects', async ({ request }) => {
    const body = (await request.json()) as { name?: string }
    if (body.name === 'err-422') return statusResponse(422, 'Invalid project payload')
    return HttpResponse.json({ ...DEMO_PROJECTS[0], id: 'prj-created', ...body }, { status: 200 })
  }),
  http.patch('*/api/projects/:projectId', async ({ params, request }) => {
    const id = String(params.projectId)
    if (id === 'err-403') return statusResponse(403, 'Forbidden')
    if (id === 'err-404') return statusResponse(404, 'Project not found')
    const body = (await request.json()) as Record<string, unknown>
    return HttpResponse.json({ ...DEMO_PROJECTS[0], id, ...body }, { status: 200 })
  }),

  // Scans
  http.get('*/api/scans', () => HttpResponse.json(DEMO_SCAN_JOBS, { status: 200 })),
  http.get('*/api/scans/:scanId', ({ params }) => {
    const id = String(params.scanId)
    const found = DEMO_SCAN_JOBS.find((s) => s.id === id)
    return found ? HttpResponse.json(found, { status: 200 }) : statusResponse(404, 'Scan not found')
  }),
  http.post('*/api/projects/:projectId/scans', ({ params }) =>
    HttpResponse.json(
      { ...DEMO_SCAN_JOBS[0], id: 'scn-new', projectId: String(params.projectId) },
      { status: 200 },
    ),
  ),

  // Findings
  http.get('*/api/findings', ({ request }) => {
    const url = new URL(request.url)
    const page = Number(url.searchParams.get('page') ?? 0)
    const pageSize = Number(url.searchParams.get('pageSize') ?? 0)
    if (page > 0 && pageSize > 0) {
      const start = (page - 1) * pageSize
      return HttpResponse.json(DEMO_FINDINGS.slice(start, start + pageSize), { status: 200 })
    }
    return HttpResponse.json(DEMO_FINDINGS, { status: 200 })
  }),
  http.get('*/api/findings/:findingId', ({ params }) => {
    const id = String(params.findingId)
    const found = DEMO_FINDINGS.find((f) => f.id === id)
    return found
      ? HttpResponse.json(found, { status: 200 })
      : statusResponse(404, 'Finding not found')
  }),

  // Reports, AI, Audit
  http.get('*/api/reports', () => HttpResponse.json(DEMO_REPORTS, { status: 200 })),
  http.get('*/api/ai/config', () => HttpResponse.json(DEMO_AI_CONFIG, { status: 200 })),
  http.get('*/api/audit-logs', () => HttpResponse.json(DEMO_AUDIT_LOGS, { status: 200 })),
]

export const errorHandlers = {
  forStatus: (method: 'get' | 'post' | 'patch', path: string, status: number, message: string) =>
    http[method](path, () => statusResponse(status, message)),
}
