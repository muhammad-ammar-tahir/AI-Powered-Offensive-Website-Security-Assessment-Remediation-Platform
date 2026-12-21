import { apiClient } from '@/lib/api-client'
import { demoArray } from '@/lib/demo'
import { DEMO_REPORTS, isDemo } from '@/mocks/demo-data'
import type { Report, ReportFormat, ReportType } from '@/types/domain'

export interface GenerateReportInput {
  projectId: string
  type: ReportType
  title: string
  dateRange: string
}

export const reportsService = {
  async list(): Promise<Report[]> {
    if (isDemo) return demoArray(DEMO_REPORTS)
    const { data } = await apiClient.get<Report[]>('/reports')
    return data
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
    const { data } = await apiClient.post<Report>('/reports', payload)
    if (
      !data?.id ||
      data.projectId !== payload.projectId ||
      !['ready', 'generating'].includes(data.status)
    ) {
      throw new Error('Report generation was not confirmed')
    }
    return data
  },

  getDownloadUrl(reportId: string, format: ReportFormat): string {
    const base = import.meta.env.VITE_API_BASE_URL || '/api'
    return `${base}/reports/${encodeURIComponent(reportId)}/download?format=${format}`
  },
}
