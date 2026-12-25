import { afterEach, expect, it, vi } from 'vitest'
import { apiClient } from '@/lib/api-client'
import { reportsService } from './reports.service'

const original = apiClient.defaults.baseURL
afterEach(() => {
  apiClient.defaults.baseURL = original
  vi.restoreAllMocks()
})
it.each(['/api/v1', '/custom/api/v2/', 'http://127.0.0.1:8765/api/v1/'])(
  'uses configured API base %s exactly once',
  (base) => {
    apiClient.defaults.baseURL = base
    const project = crypto.randomUUID(),
      id = crypto.randomUUID()
    expect(reportsService.downloadUrl(project, id, 'pdf')).toBe(
      base.replace(/\/$/, '') + '/projects/' + project + '/reports/' + id + '/download?format=pdf',
    )
    expect(() => reportsService.downloadUrl(project, '../other', 'json')).toThrow()
  },
)
it('rejects another project and mismatched retry keys', async () => {
  const project = crypto.randomUUID()
  const data = {
    project_id: crypto.randomUUID(),
    id: crypto.randomUUID(),
    request_key: crypto.randomUUID(),
    type: 'technical',
    status: 'queued',
    formats: [],
    progress: 0,
    created_at: '2026-12-24T01:00:00Z',
    updated_at: '2026-12-24T01:00:00Z',
    expires_at: '2026-12-25T01:00:00Z',
  }
  vi.spyOn(apiClient, 'get').mockResolvedValue({ data: [data] })
  await expect(reportsService.projectReports(project)).rejects.toThrow()
  vi.spyOn(apiClient, 'post').mockResolvedValue({ data: { ...data, project_id: project } })
  await expect(reportsService.request(project, 'technical', crypto.randomUUID())).rejects.toThrow()
})
