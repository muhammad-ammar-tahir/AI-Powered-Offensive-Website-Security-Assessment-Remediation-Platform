import { z } from 'zod'
import { apiClient } from '@/lib/api-client'
import { demoArray } from '@/lib/demo'
import { DEMO_REPORTS, isDemo } from '@/mocks/demo-data'
import type { Report, ReportType } from '@/types/domain'

export interface GenerateReportInput {
  projectId: string
  type: ReportType
  title: string
  dateRange: string
}

const artifact = z.enum(['pdf', 'html', 'json', 'sarif'])
const timestamp = z.iso.datetime({ offset: true })
const exportRow = z.object({
  id: z.uuid(),
  project_id: z.uuid(),
  request_key: z.uuid(),
  type: z.enum(['executive', 'technical']),
  status: z.enum(['queued', 'generating', 'failed', 'ready']),
  progress: z.int().min(0).max(100),
  formats: z.array(artifact),
  created_at: timestamp,
  updated_at: timestamp,
  expires_at: timestamp,
})
export type ExportRow = z.infer<typeof exportRow>
function path(project: string) {
  return '/projects/' + z.uuid().parse(project) + '/reports'
}

export const reportsService = {
  async projectReports(project: string, offset = 0) {
    const { data } = await apiClient.get(path(project), { params: { offset, limit: 20 } })
    return z.array(exportRow.extend({ project_id: z.literal(project) })).parse(data)
  },
  async summary(project: string) {
    const { data } = await apiClient.get(path(project) + '/summary')
    const count = z.int().nonnegative()
    return z
      .object({
        project_id: z.literal(project),
        imports: count,
        review: count,
        overdue: count,
        ready: count,
      })
      .parse(data)
  },
  async request(project: string, type: ReportType, key: string) {
    const { data } = await apiClient.post(path(project), { type, request_key: key })
    return exportRow
      .extend({
        project_id: z.literal(project),
        type: z.literal(type),
        request_key: z.literal(key),
      })
      .parse(data)
  },
  downloadUrl(project: string, id: string, format: z.infer<typeof artifact>) {
    return apiClient.getUri({
      url: path(project) + '/' + z.uuid().parse(id) + '/download',
      params: { format: artifact.parse(format) },
    })
  },

  async list(): Promise<Report[]> {
    if (isDemo) return demoArray(DEMO_REPORTS)
    throw new Error('Choose a project to list reports')
  },

  async generate(payload: GenerateReportInput): Promise<Report> {
    if (isDemo) {
      return {
        id: `rep-${Date.now().toString(36)}`,
        projectId: payload.projectId,
        type: payload.type,
        title: payload.title,
        dateRange: payload.dateRange,
        formats: ['html', 'pdf'],
        status: 'generating',
        progress: 15,
        summarySnippet: 'Compiling normalized findings and redacted evidence...',
        severityCounts: { critical: 0, high: 0, medium: 0, low: 0, info: 0 },
        _demo: true,
      } as Report & { _demo: true }
    }
    throw new Error('Use the project export request')
  },
}
