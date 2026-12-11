import { apiClient } from '@/lib/api-client'
import { NotFoundError, ValidationError } from '@/lib/errors'
import { AssessmentConfigSchema } from '@/lib/zod-schemas'
import { DEMO_SCAN_ARTIFACTS, DEMO_SCAN_EVENTS, DEMO_SCAN_JOBS, isDemo } from '@/mocks/demo-data'
import type { AssessmentConfig, ScanArtifact, ScanEvent, ScanJob } from '@/types/domain'

export interface CreateScanInput {
  projectId: string
  assessmentConfig?: AssessmentConfig | null
}

interface BackendScanJob {
  id: string
  project_id?: string
  projectId?: string
  depth: ScanJob['depth']
  profile: ScanJob['profile']
  status: ScanJob['status']
  stage: string
  started_at?: string | null
  startedAt?: string | null
  finished_at?: string | null
  finishedAt?: string | null
  created_at?: string
  progress: number
}

interface BackendScanEvent {
  id?: string
  job_id?: string
  jobId?: string
  timestamp: string
  scanner: string
  level: ScanEvent['level']
  message: string
}

function mapScanJob(raw: BackendScanJob): ScanJob {
  return {
    id: raw.id,
    projectId: raw.projectId ?? raw.project_id ?? '',
    depth: raw.depth,
    profile: raw.profile,
    status: raw.status,
    stage: raw.stage,
    startedAt: raw.startedAt ?? raw.started_at ?? raw.created_at ?? new Date().toISOString(),
    finishedAt: raw.finishedAt ?? raw.finished_at ?? null,
    progress: raw.progress,
  }
}

function mapScanEvent(raw: BackendScanEvent): ScanEvent {
  return {
    jobId: raw.jobId ?? raw.job_id ?? '',
    timestamp: raw.timestamp,
    scanner: raw.scanner,
    level: raw.level,
    message: raw.message,
  }
}

function demoArray<T>(items: T[]): T[] & { _demo: true } {
  return Object.assign([...items], { _demo: true as const })
}

export const scansService = {
  async list(projectId?: string): Promise<ScanJob[]> {
    if (isDemo) {
      const items = projectId
        ? DEMO_SCAN_JOBS.filter((j) => j.projectId === projectId)
        : DEMO_SCAN_JOBS
      return demoArray(items)
    }
    const url = projectId ? `/projects/${projectId}/scans` : '/scans'
    const { data } = await apiClient.get<BackendScanJob[] | { items: BackendScanJob[] }>(url)
    const items = Array.isArray(data) ? data : data.items
    return items.map(mapScanJob)
  },

  async getById(scanId: string): Promise<ScanJob> {
    if (isDemo) {
      const job = DEMO_SCAN_JOBS.find((j) => j.id === scanId)
      if (!job) throw new NotFoundError(`Scan ${scanId} not found`)
      return { ...job, _demo: true } as ScanJob & { _demo: true }
    }
    const { data } = await apiClient.get<BackendScanJob | { job: BackendScanJob }>(
      `/scans/${scanId}`,
    )
    const rawJob = 'job' in data ? data.job : data
    return mapScanJob(rawJob)
  },

  async start(input: CreateScanInput): Promise<ScanJob> {
    const parsed = AssessmentConfigSchema.safeParse(input.assessmentConfig)
    if (!parsed.success) {
      throw new ValidationError('Assessment configuration missing — re-run the wizard')
    }

    if (isDemo) {
      const job: ScanJob = {
        id: `scn-${Date.now().toString(36)}`,
        projectId: input.projectId,
        depth: parsed.data.depth,
        profile: parsed.data.profile,
        status: 'queued',
        stage: 'Provisioning Isolated Worker',
        startedAt: new Date().toISOString(),
        finishedAt: null,
        progress: 0,
      }
      return { ...job, _demo: true } as ScanJob & { _demo: true }
    }
    const isRisky = parsed.data.depth === 'deep' || parsed.data.profile === 'active'
    const { data } = await apiClient.post<
      BackendScanJob | { job_id: string; status: ScanJob['status'] }
    >(
      `/projects/${input.projectId}/scans`,
      { ...parsed.data, acknowledgeRisk: isRisky },
      isRisky ? { headers: { 'X-Confirm-Risky': 'yes' } } : undefined,
    )
    if ('job_id' in data) {
      return {
        id: data.job_id,
        projectId: input.projectId,
        depth: parsed.data.depth,
        profile: parsed.data.profile,
        status: data.status,
        stage: 'queued',
        startedAt: new Date().toISOString(),
        finishedAt: null,
        progress: 0,
      }
    }
    return mapScanJob(data)
  },

  async abort(scanId: string): Promise<ScanJob> {
    if (isDemo) {
      const existing = DEMO_SCAN_JOBS.find((j) => j.id === scanId)
      if (!existing) throw new NotFoundError(`Scan ${scanId} not found`)
      return {
        ...existing,
        id: scanId,
        status: 'aborted',
        finishedAt: new Date().toISOString(),
        _demo: true,
      } as ScanJob & { _demo: true }
    }
    const { data } = await apiClient.post<BackendScanJob>(`/scans/${scanId}/cancel`)
    return mapScanJob(data)
  },

  async getEvents(scanId: string): Promise<ScanEvent[]> {
    if (isDemo) {
      return demoArray(DEMO_SCAN_EVENTS.filter((e) => e.jobId === scanId || scanId === 'scn-8492'))
    }
    const { data } = await apiClient.get<{ events: BackendScanEvent[] } | BackendScanEvent[]>(
      `/scans/${scanId}`,
    )
    const events = Array.isArray(data) ? data : data.events
    return events.map(mapScanEvent)
  },

  async getArtifacts(scanId: string): Promise<ScanArtifact[]> {
    if (isDemo) {
      return demoArray(DEMO_SCAN_ARTIFACTS.filter((a) => a.jobId === scanId))
    }
    const { data } = await apiClient.get<ScanArtifact[]>(`/scans/${scanId}/artifacts`)
    return data
  },
}
