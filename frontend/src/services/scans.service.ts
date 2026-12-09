import { apiClient } from '@/lib/api-client'
import type { AssessmentConfigFormValues } from '@/lib/zod-schemas'
import { DEMO_SCAN_ARTIFACTS, DEMO_SCAN_EVENTS, DEMO_SCAN_JOBS, isDemo } from '@/mocks/demo-data'
import type { ScanArtifact, ScanEvent, ScanJob } from '@/types/domain'

export const scansService = {
  async list(projectId?: string): Promise<ScanJob[]> {
    if (isDemo) {
      return projectId ? DEMO_SCAN_JOBS.filter((j) => j.projectId === projectId) : DEMO_SCAN_JOBS
    }
    const { data } = await apiClient.get<ScanJob[]>('/scans', {
      params: projectId ? { projectId } : undefined,
    })
    return data
  },

  async getById(scanId: string): Promise<ScanJob> {
    if (isDemo) {
      const job = DEMO_SCAN_JOBS.find((j) => j.id === scanId) ?? DEMO_SCAN_JOBS[0]
      if (!job) throw new Error(`Scan ${scanId} not found`)
      return job
    }
    const { data } = await apiClient.get<ScanJob>(`/scans/${scanId}`)
    return data
  },

  async start(projectId: string, config: AssessmentConfigFormValues): Promise<ScanJob> {
    if (isDemo) {
      return {
        id: `scn-${Date.now().toString(36)}`,
        projectId,
        depth: config.depth,
        profile: config.profile,
        status: 'queued',
        stage: 'Provisioning Isolated Worker',
        startedAt: new Date().toISOString(),
        finishedAt: null,
        progress: 0,
      }
    }
    const { data } = await apiClient.post<ScanJob>(`/projects/${projectId}/scans`, config)
    return data
  },

  async abort(scanId: string): Promise<ScanJob> {
    if (isDemo) {
      const existing = DEMO_SCAN_JOBS.find((j) => j.id === scanId) ?? DEMO_SCAN_JOBS[0]
      return {
        ...existing,
        id: scanId,
        status: 'aborted',
        finishedAt: new Date().toISOString(),
      }
    }
    const { data } = await apiClient.post<ScanJob>(`/scans/${scanId}/abort`)
    return data
  },

  async getEvents(scanId: string): Promise<ScanEvent[]> {
    if (isDemo) {
      return DEMO_SCAN_EVENTS.filter((e) => e.jobId === scanId || scanId === 'scn-8492')
    }
    const { data } = await apiClient.get<ScanEvent[]>(`/scans/${scanId}/events`)
    return data
  },

  async getArtifacts(scanId: string): Promise<ScanArtifact[]> {
    if (isDemo) {
      return DEMO_SCAN_ARTIFACTS.filter((a) => a.jobId === scanId)
    }
    const { data } = await apiClient.get<ScanArtifact[]>(`/scans/${scanId}/artifacts`)
    return data
  },
}
