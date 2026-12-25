import { apiClient } from '@/lib/api-client'
import { demoArray, isDemoMode } from '@/lib/demo'
import {
  NotFoundError,
  NotImplementedError,
  requireResponse,
  ServerError,
  ValidationError,
} from '@/lib/errors'
import { AssessmentConfigSchema } from '@/lib/zod-schemas'
import { DEMO_SCAN_ARTIFACTS, DEMO_SCAN_EVENTS, DEMO_SCAN_JOBS, isDemo } from '@/mocks/demo-data'
import type { AssessmentConfig, ScanArtifact, ScanEvent, ScanJob } from '@/types/domain'

export interface CreateScanInput {
  acknowledgeRisk?: boolean
  projectId: string
  assessmentConfig?: AssessmentConfig | null
  executionMode?: ScanJob['execution_mode']
}

interface BackendScanJob {
  cleanup_attempts?: number
  cleanup_status?: ScanJob['cleanupStatus']
  id: string
  project_id?: string
  projectId?: string
  depth: ScanJob['depth']
  profile: ScanJob['profile']
  status: ScanJob['status']
  execution_mode?: ScanJob['execution_mode']
  stage: string
  started_at?: string | null
  startedAt?: string | null
  finished_at?: string | null
  finishedAt?: string | null
  created_at?: string
  progress: number
  result_summary?: ScanJob['result_summary']
}

interface BackendScanEvent {
  id?: string
  event_id?: string
  job_id?: string
  jobId?: string
  timestamp: string
  created_at?: string
  scanner: string
  level: ScanEvent['level']
  message: string
}

function mapScanJob(raw: BackendScanJob): ScanJob {
  const projectId = raw?.projectId ?? raw?.project_id
  requireResponse(
    typeof raw?.id === 'string' &&
      raw.id &&
      typeof projectId === 'string' &&
      projectId &&
      typeof raw.stage === 'string' &&
      Number.isInteger(raw.progress) &&
      raw.progress >= 0 &&
      raw.progress <= 100 &&
      ['queued', 'running', 'completed', 'failed', 'aborted'].includes(raw.status),
  )
  return {
    id: raw.id,
    projectId,
    depth: raw.depth,
    profile: raw.profile,
    status: raw.status,
    execution_mode: raw.execution_mode,
    stage: raw.stage,
    startedAt: raw.startedAt ?? raw.started_at ?? '',
    finishedAt: raw.finishedAt ?? raw.finished_at ?? null,
    progress: raw.progress,
    result_summary: raw.result_summary ?? null,
    cleanupStatus: raw.cleanup_status ?? null,
    cleanupAttempts: Number.isSafeInteger(raw.cleanup_attempts) ? raw.cleanup_attempts : 0,
  }
}

function mapScanEvent(raw: BackendScanEvent, jobId: string): ScanEvent {
  requireResponse(
    (raw?.jobId ?? raw?.job_id) === jobId &&
      typeof raw.message === 'string' &&
      typeof raw.timestamp === 'string' &&
      typeof raw.scanner === 'string' &&
      typeof raw.level === 'string',
  )
  return {
    event_id: raw.event_id ?? raw.id,
    jobId,
    timestamp: raw.timestamp,
    created_at: raw.created_at ?? raw.timestamp,
    scanner: raw.scanner,
    level: raw.level,
    message: raw.message,
  }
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
    const items = Array.isArray(data) ? data : data?.items
    requireResponse(Array.isArray(items))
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
    requireResponse(data && typeof data === 'object')
    const rawJob = 'job' in data ? data.job : data
    requireResponse(rawJob)
    if (rawJob.id !== scanId || !(rawJob.projectId ?? rawJob.project_id)) {
      throw new NotFoundError('Scan unavailable')
    }
    return mapScanJob(rawJob)
  },

  async start(input: CreateScanInput): Promise<ScanJob> {
    const parsed = AssessmentConfigSchema.safeParse(input.assessmentConfig)
    if (!parsed.success) {
      throw new ValidationError('Assessment configuration missing — re-run the wizard')
    }

    const isRisky = parsed.data.depth === 'deep' || parsed.data.profile === 'active'
    const acknowledged = isRisky && input.acknowledgeRisk === true
    if (isRisky && !acknowledged) {
      throw new ValidationError('Explicit confirmation is required for this assessment')
    }

    if (isDemo) {
      if (!isDemoMode) {
        throw new NotImplementedError('Demo scan creation requires VITE_DEMO_MODE=true')
      }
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
    const executionMode = input.executionMode ?? 'orchestration_test'
    const { data } = await apiClient.post<
      | BackendScanJob
      | { job_id: string; status: ScanJob['status']; execution_mode?: ScanJob['execution_mode'] }
    >(
      `/projects/${input.projectId}/scans`,
      { ...parsed.data, acknowledgeRisk: acknowledged, execution_mode: executionMode },
      acknowledged ? { headers: { 'X-Confirm-Risky': 'yes' } } : undefined,
    )
    if ('job_id' in data) {
      return {
        id: data.job_id,
        projectId: input.projectId,
        depth: parsed.data.depth,
        profile: parsed.data.profile,
        status: data.status,
        execution_mode: data.execution_mode ?? executionMode,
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
      if (!isDemoMode) {
        throw new NotImplementedError('Demo scan cancellation requires VITE_DEMO_MODE=true')
      }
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

  async getEventsPage(
    scanId: string,
    cursor?: string | null,
  ): Promise<{ events: ScanEvent[]; nextCursor: string | null }> {
    if (isDemo) {
      return {
        events: demoArray(DEMO_SCAN_EVENTS.filter((e) => e.jobId === scanId)),
        nextCursor: null,
      }
    }
    const { data } = await apiClient.get<
      { events: BackendScanEvent[]; next_cursor?: string | null } | BackendScanEvent[]
    >(`/scans/${scanId}`, cursor ? { params: { cursor } } : undefined)
    requireResponse(data && typeof data === 'object')
    const rawEvents = Array.isArray(data) ? data : data.events
    const nextCursor = Array.isArray(data) ? null : (data.next_cursor ?? null)
    requireResponse(
      Array.isArray(rawEvents) && (nextCursor === null || typeof nextCursor === 'string'),
    )
    return {
      events: rawEvents.map((event) => mapScanEvent(event, scanId)),
      nextCursor,
    }
  },

  async getEvents(scanId: string): Promise<ScanEvent[]> {
    if (isDemo) {
      return demoArray(DEMO_SCAN_EVENTS.filter((e) => e.jobId === scanId))
    }
    const all: ScanEvent[] = []
    const seen = new Set<string>()
    let cursor: string | null = null
    for (let page = 0; page < 50; page += 1) {
      const res = await this.getEventsPage(scanId, cursor)
      all.push(...res.events)
      if (res.nextCursor === null) return all
      requireResponse(res.nextCursor && !seen.has(res.nextCursor))
      seen.add(res.nextCursor)
      cursor = res.nextCursor
    }
    throw new ServerError(502, 'Scan history pagination exceeded limit')
  },

  async getArtifacts(scanId: string): Promise<ScanArtifact[]> {
    if (isDemo) {
      return demoArray(DEMO_SCAN_ARTIFACTS.filter((a) => a.jobId === scanId))
    }
    const { data } = await apiClient.get<ScanArtifact[]>(`/scans/${scanId}/artifacts`)
    return data
  },
}
