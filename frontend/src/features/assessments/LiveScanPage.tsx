import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowDown,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Circle,
  Clock,
  Loader2,
  OctagonX,
  Radar,
  RefreshCw,
  WifiOff,
} from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/shared/ConfirmDialog'
import { CopyableId } from '@/components/shared/CopyableId'
import { EmptyState } from '@/components/shared/EmptyState'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { ExecutionModeBadge } from '@/components/shared/ExecutionModeBadge'
import { LoadingSkeleton } from '@/components/shared/LoadingSkeleton'
import { SeverityBadge } from '@/components/shared/SeverityBadge'
import { StatusPill } from '@/components/shared/StatusPill'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { useAuth } from '@/features/auth'
import { useWebSocket } from '@/hooks/useWebSocket'
import { NotFoundError } from '@/lib/errors'
import { queryKeys } from '@/lib/query-keys'
import { cn } from '@/lib/utils'
import { isDemo } from '@/mocks/demo-data'
import { findingsService } from '@/services/findings.service'
import { projectsService } from '@/services/projects.service'
import { scansService } from '@/services/scans.service'
import type {
  Finding,
  FindingSeverity,
  ScanEvent,
  ScanJob,
  WebSocketScanEvent,
} from '@/types/domain'

const CANONICAL_STAGES = [
  'Recon',
  'DNS & Scope validation',
  'Web security',
  'Source analysis',
  'Dependencies',
  'Normalization',
] as const

const SEVERITY_ORDER: FindingSeverity[] = ['critical', 'high', 'medium', 'low', 'info']

function formatElapsed(startedAt: string, finishedAt: string | null, nowMs: number): string {
  if (!startedAt) return '—'
  const startMs = new Date(startedAt).getTime()
  const endMs = finishedAt ? new Date(finishedAt).getTime() : nowMs
  const totalSec = Math.max(0, Math.floor((endMs - startMs) / 1000))
  const hours = Math.floor(totalSec / 3600)
  const mins = Math.floor((totalSec % 3600) / 60)
  const secs = totalSec % 60
  const pad = (n: number) => String(n).padStart(2, '0')
  return hours > 0 ? `${pad(hours)}:${pad(mins)}:${pad(secs)}` : `${pad(mins)}:${pad(secs)}`
}

export function CleanupStatus({ job }: { job: Pick<ScanJob, 'cleanupStatus' | 'cleanupAttempts'> }) {
  const attempts = job.cleanupAttempts ?? 0
  if (job.cleanupStatus === 'pending' && Number.isSafeInteger(attempts) && attempts > 0) {
    return (
      <span role="status" className="text-xs text-[#fbbf24]">
        Cleanup still pending after {attempts} failed {attempts === 1 ? 'attempt' : 'attempts'}. Retry scheduled.
      </span>
    )
  }
  return (
    <span role="status" className="text-xs text-[#94a3b8]">
      {job.cleanupStatus === 'completed'
        ? 'Cleanup completed'
        : job.cleanupStatus === 'pending'
          ? 'Cleanup pending'
          : 'Cleanup status unavailable'}
    </span>
  )
}

export function RecoveryNotice({ job }: { job: Pick<ScanJob, 'stage' | 'status'> }) {
  const held = job.status === 'queued' && job.stage === 'dispatch_review'
  const interrupted = job.status === 'failed' && job.stage === 'stale_timeout'
  if (!held && !interrupted) return null
  return (
    <span role="status" className="text-xs text-[#fbbf24]">
      {held
        ? 'Dispatch unconfirmed. Job held for manual review.'
        : 'Execution interrupted. Review the job before starting another.'}
    </span>
  )
}

export function LiveScanPage() {
  const { jobId = '' } = useParams<{ jobId: string }>()
  return <LiveScanView key={jobId} jobId={jobId} />
}

function LiveScanView({ jobId }: { jobId: string }) {
  const { currentUser } = useAuth()
  const queryClient = useQueryClient()

  const [abortOpen, setAbortOpen] = useState(false)
  const [aborting, setAborting] = useState(false)
  const receivedLogIds = useRef(new Set<string>())
  const [liveLogs, setLiveLogs] = useState<ScanEvent[]>([])
  const [liveFindings, setLiveFindings] = useState<Finding[]>([])
  const [stageOverride, setStageOverride] = useState<{
    stage: string
    progress: number
  } | null>(null)
  const [stageDurations, setStageDurations] = useState<Record<string, string>>({})
  const [expandedSeverities, setExpandedSeverities] = useState<Record<string, boolean>>({
    critical: true,
  })
  const [autoScroll, setAutoScroll] = useState(true)
  const [nowMs, setNowMs] = useState(() => Date.now())

  const logContainerRef = useRef<HTMLDivElement | null>(null)
  const wsStatusRef = useRef<string>('idle')

  const jobQuery = useQuery({
    queryKey: queryKeys.scans.detail(jobId),
    queryFn: () => scansService.getById(jobId),
    refetchInterval: (query) => {
      if (!isDemo && query.state.data?.status === 'queued') return 15000
      if (query.state.data?.cleanupStatus === 'pending') return 15000
      const st = query.state.data?.status
      const active = st === 'running' || st === 'queued'
      if (!active) return false
      return wsStatusRef.current === 'disconnected' || wsStatusRef.current === 'idle' ? 5000 : false
    },
  })

  const job: ScanJob | undefined = jobQuery.data

  const projectQuery = useQuery({
    queryKey: queryKeys.projects.detail(job?.projectId ?? ''),
    queryFn: () => projectsService.getById(job?.projectId ?? ''),
    enabled: Boolean(job?.projectId),
  })

  const eventsQuery = useQuery({
    queryKey: queryKeys.scans.events(jobId),
    queryFn: () => scansService.getEvents(jobId),
    refetchInterval: () => {
      const st = job?.status
      const active = st === 'running' || st === 'queued'
      if (!active) return false
      return wsStatusRef.current === 'disconnected' || wsStatusRef.current === 'idle' ? 5000 : false
    },
  })

  const offline = job?.execution_mode === 'simulation' || job?.execution_mode === 'orchestration_test'
  const initialFindingsQuery = useQuery({
    queryKey: queryKeys.findings.list({ projectId: job?.projectId }),
    queryFn: () => findingsService.list({ projectId: job?.projectId }),
    enabled: Boolean(job?.projectId) && !offline,
  })

  const handleWsEnvelope = useCallback(
    (envelope: WebSocketScanEvent) => {
      if (envelope.type === 'scan.stage') {
        if (envelope.payload.jobId !== jobId) return
        setStageOverride({ stage: envelope.payload.stage, progress: envelope.payload.progress })
        setStageDurations((prev) => ({
          ...prev,
          [envelope.payload.stage]: 'active',
        }))
      } else if (envelope.type === 'scan.log') {
        if (envelope.payload.jobId !== jobId) return
        const eventId = envelope.event_id ?? envelope.payload.event_id
        if (eventId) {
          if (receivedLogIds.current.has(eventId)) return
          receivedLogIds.current.add(eventId)
        }
        const entry = eventId ? { ...envelope.payload, event_id: eventId } : envelope.payload
        setLiveLogs((prev) => [...prev, entry])
      } else if (envelope.type === 'scan.finding') {
        setLiveFindings((prev) => [envelope.payload, ...prev])
        toast.info('1 new finding')
      } else if (envelope.type === 'scan.completed') {
        if (envelope.payload.jobId !== jobId) return
        setStageOverride(null)
        void queryClient.invalidateQueries({ queryKey: queryKeys.scans.detail(jobId) })
        void queryClient.invalidateQueries({ queryKey: queryKeys.scans.events(jobId) })
        if (envelope.payload.status === 'failed') {
          toast.error('Assessment failed')
        } else if (envelope.payload.status === 'aborted') {
          toast.warning('Assessment aborted')
        } else if (envelope.payload.status === 'completed') {
          toast.success('Job completed')
        }
      }
    },
    [jobId, queryClient],
  )

  const handleWsReconnect = useCallback(() => {
    void jobQuery.refetch()
    void eventsQuery.refetch()
  }, [jobQuery, eventsQuery])

  const ws = useWebSocket({
    path: `/api/v1/ws/scans/${jobId}`,
    enabled: Boolean(jobId) && !isDemo,
    onEnvelope: handleWsEnvelope,
    onReconnect: handleWsReconnect,
  })

  useEffect(() => {
    wsStatusRef.current = ws.status
  }, [ws.status])

  useEffect(() => {
    if (job?.status !== 'running') return
    const timer = window.setInterval(() => {
      setNowMs(Date.now())
    }, 1000)
    return () => window.clearInterval(timer)
  }, [job?.status])

  const allLogs = useMemo(() => {
    const base = eventsQuery.data ?? []
    const byKey = new Map<string, ScanEvent>()
    for (const ev of [...base, ...liveLogs]) {
      const key = ev.event_id || `${ev.timestamp}:${ev.scanner}:${ev.message}`
      if (!byKey.has(key)) {
        byKey.set(key, ev)
      }
    }
    return Array.from(byKey.values()).sort((a, b) => {
      const ta = new Date(a.created_at ?? a.timestamp).getTime()
      const tb = new Date(b.created_at ?? b.timestamp).getTime()
      return ta - tb
    })
  }, [eventsQuery.data, liveLogs])

  const allFindings = useMemo(() => {
    const base = initialFindingsQuery.data ?? []
    const seen = new Set<string>()
    const merged: Finding[] = []
    for (const f of [...liveFindings, ...base]) {
      if (f.projectId === job?.projectId && !seen.has(f.id)) {
        seen.add(f.id)
        merged.push(f)
      }
    }
    return merged
  }, [initialFindingsQuery.data, liveFindings, job?.projectId])

  useEffect(() => {
    if (!autoScroll || !logContainerRef.current) return
    logContainerRef.current.scrollTop = logContainerRef.current.scrollHeight
  }, [allLogs.length, autoScroll])

  const handleLogScroll = () => {
    const el = logContainerRef.current
    if (!el) return
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 24
    setAutoScroll(atBottom)
  }

  const handleAbort = async () => {
    if (!job) return
    setAborting(true)
    try {
      const updated = await scansService.abort(job.id)
      if (updated.id !== job.id || updated.status !== 'aborted')
        throw new Error('Abort not confirmed')
      queryClient.setQueryData(queryKeys.scans.detail(jobId), updated)
      toast.success(`Scan ${job.id} aborted`)
      setAbortOpen(false)
    } catch {
      toast.error('Failed to abort scan')
    } finally {
      setAborting(false)
    }
  }

  const socketLogCount = <span data-testid="ws-event-count">{liveLogs.length}</span>

  if (jobQuery.isLoading) {
    return (
      <div className="space-y-6">
        <LoadingSkeleton variant="card" count={2} />
        {liveLogs.length > 0 && (
          <section aria-label="Live Log Stream">
            <h2>Live Log Stream ({socketLogCount})</h2>
            {liveLogs.map((entry, index) => (
              <p key={entry.event_id ?? index}>{entry.message}</p>
            ))}
          </section>
        )}
        <LoadingSkeleton variant="table-row" count={6} columns={3} />
      </div>
    )
  }

  if (jobQuery.error instanceof NotFoundError) {
    return (
      <EmptyState
        icon={Radar}
        title="Scan not found"
        description={`No assessment job matched ID ${jobId}.`}
        action={
          <Button
            asChild
            className="bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
          >
            <Link to="/scans">Back to Scans</Link>
          </Button>
        }
      />
    )
  }

  if (jobQuery.error || !job) {
    return (
      <ErrorPanel
        title="Unable to load scan job"
        code="SCAN_JOB_FETCH_FAILED"
        error={jobQuery.error}
        onRetry={() => void jobQuery.refetch()}
      />
    )
  }

  const currentStage = job.status === 'running' ? stageOverride?.stage ?? job.stage : job.stage
  const currentProgress = stageOverride?.progress ?? job.progress
  const hasAnyEvent = allLogs.length > 0 || currentProgress > 0 || Boolean(currentStage)

  const currentStageIdx = CANONICAL_STAGES.findIndex(
    (s) => s.toLowerCase() === currentStage.toLowerCase(),
  )
  const findingsAvailable = !offline && initialFindingsQuery.isSuccess && Boolean(job.projectId)
  const findingsStatus = initialFindingsQuery.isFetching
    ? 'Loading findings…'
    : offline ? 'Findings unavailable. No security assessment was performed.' : 'Findings unavailable'

  const findingsBySeverity = SEVERITY_ORDER.map((sev) => ({
    severity: sev,
    items: allFindings.filter((f) => f.severity === sev),
  }))

  return (
    <div className="space-y-5">
      {!ws.isConfigured && !isDemo ? (
        <div
          role="status"
          className="flex items-center gap-2 rounded-xl border border-[#1e293b] bg-[#0f172a] px-4 py-2.5 text-xs text-[#94a3b8]"
        >
          <WifiOff className="h-4 w-4 shrink-0 text-[#fbbf24]" aria-hidden="true" />
          <span>Live updates disabled — set VITE_WS_URL</span>
        </div>
      ) : null}

      {ws.status === 'disconnected' ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#fbbf24]/50 bg-[#fbbf24]/10 px-4 py-2.5 text-xs text-[#fbbf24]"
        >
          <span className="font-medium">
            Live connection lost · reconnecting… (attempt {ws.reconnectAttempt})
          </span>
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={ws.reconnect}
            className="h-7 border-[#fbbf24]/40 bg-[#090d16] text-xs text-[#fbbf24] hover:bg-[#fbbf24]/15"
          >
            <RefreshCw className="mr-1.5 h-3 w-3" aria-hidden="true" />
            Retry now
          </Button>
        </div>
      ) : null}

      {job.status === 'completed' ? (
        <div
          role="status"
          className={cn(
            'flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3',
            job.execution_mode === 'real'
              ? 'border-[#34d399]/40 bg-[#34d399]/10'
              : 'border-[#fbbf24]/40 bg-[#fbbf24]/10',
          )}
        >
          <div
            className={cn(
              'flex items-center gap-2 text-sm font-medium',
              job.execution_mode === 'real' ? 'text-[#34d399]' : 'text-[#fbbf24]',
            )}
          >
            <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>
              {job.execution_mode === 'real'
                ? 'Assessment completed.'
                : job.execution_mode === 'orchestration_test'
                  ? job.result_summary?.execution_path === 'fake_supervisor'
                    ? 'Local pipeline test completed with a fake supervisor. No security assessment was performed.'
                    : 'Pipeline test completed — not a security assessment.'
                  : job.execution_mode === 'simulation'
                    ? 'Simulation completed. No security assessment was performed.'
                    : 'Job completed. Execution mode unavailable.'}
            </span>
          </div>
          {findingsAvailable && (
            <Button
              asChild
              size="sm"
              className="bg-[#22d3ee] text-xs font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
            >
              <Link to={`/findings?projectId=${job.projectId}`}>View Findings</Link>
            </Button>
          )}
        </div>
      ) : null}

      <div className="flex flex-col gap-4 rounded-xl border border-[#1e293b] bg-[#0f172a] p-5 lg:flex-row lg:items-center lg:justify-between">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-xl font-bold tracking-tight text-[#f8fafc]">
              {projectQuery.data?.name ?? job.projectId}
            </h1>
            <CopyableId value={job.id} label="Scan ID" />
            {isDemo ? (
              <Badge className="border border-[#ef4444]/40 bg-[#ef4444]/15 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-[#ef4444]">
                DEMO
              </Badge>
            ) : null}
            {job.status === 'running' ? (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-[#34d399]/40 bg-[#34d399]/15 px-2.5 py-0.5 text-xs font-semibold tracking-wider text-[#34d399]">
                <span className="relative flex h-2 w-2" aria-hidden="true">
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#34d399] opacity-75" />
                  <span className="relative inline-flex h-2 w-2 rounded-full bg-[#34d399]" />
                </span>
                SCANNING
              </span>
            ) : (
              <StatusPill status={job.status} pulse={false} />
            )}
            <ExecutionModeBadge mode={job.execution_mode} />
            {!isDemo && <RecoveryNotice job={job} />}
            {!isDemo && ['aborted', 'failed', 'completed'].includes(job.status) && (
              <CleanupStatus job={job} />
            )}
          </div>
          <p className="font-mono text-xs text-[#94a3b8]">
            {projectQuery.data?.url ?? '—'} · {job.depth} / {job.profile}
          </p>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-3">
          <div className="flex items-center gap-2 rounded-lg border border-[#1e293b] bg-[#090d16] px-3 py-2 font-mono text-xs text-[#f8fafc] tabular-nums">
            <Clock className="h-3.5 w-3.5 text-[#22d3ee]" aria-hidden="true" />
            <span>{formatElapsed(job.startedAt, job.finishedAt, nowMs)}</span>
          </div>

          {currentUser?.role === 'head' && (job.status === 'running' || job.status === 'queued') ? (
            <Button
              type="button"
              onClick={() => setAbortOpen(true)}
              className="border border-[#ef4444] bg-[#ef4444]/15 text-xs font-semibold text-[#ef4444] hover:bg-[#ef4444]/25"
            >
              <OctagonX className="mr-1.5 h-4 w-4" aria-hidden="true" />
              Abort Scan
            </Button>
          ) : null}
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-12">
        <div className="space-y-5 lg:col-span-8">
          {job.result_summary ? (
            <Card className="border-[#1e293b] bg-[#0f172a]">
              <CardHeader className="border-b border-[#1e293b] px-5 py-3">
                <CardTitle className="text-sm font-semibold text-[#f8fafc]">
                  Result Summary
                </CardTitle>
              </CardHeader>
              <CardContent className="grid gap-3 p-5 text-xs sm:grid-cols-3">
                <div>
                  <span className="text-[#94a3b8]">Mode</span>
                  <p className="mt-1 font-mono text-[#f8fafc]">{job.execution_mode ?? 'Unavailable'}</p>
                </div>
                <div>
                  <span className="text-[#94a3b8]">
                    {offline ? 'Security coverage' : 'Findings Count'}
                  </span>
                  <p className="mt-1 font-mono text-[#f8fafc]">
                    {offline ? 'Unavailable' : findingsAvailable ? job.result_summary.findings_count : '—'}
                  </p>
                </div>
                <div>
                  <span className="text-[#94a3b8]">Security Assessment</span>
                  <p className="mt-1 font-mono text-[#f8fafc]">
                    {job.execution_mode === 'real' && job.result_summary.is_security_assessment
                      ? 'Yes'
                      : 'No (non-assessment)'}
                  </p>
                </div>
              </CardContent>
            </Card>
          ) : null}

          <Card className="border-[#1e293b] bg-[#0f172a]">
            <CardHeader className="border-b border-[#1e293b] px-5 py-4">
              <div className="flex items-center justify-between">
                <CardTitle className="text-sm font-semibold text-[#f8fafc]">
                  {hasAnyEvent
                    ? isDemo && currentStageIdx >= 0
                      ? `Stage ${currentStageIdx + 1} of ${CANONICAL_STAGES.length}: ${currentStage}`
                      : currentStage || 'Stage unavailable'
                    : 'Waiting for first event…'}
                </CardTitle>
                <span className="font-mono text-xs font-semibold text-[#22d3ee] tabular-nums">
                  {currentProgress}%
                </span>
              </div>
              <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-[#090d16]">
                <div
                  className="h-full rounded-full bg-[#22d3ee] transition-all duration-300"
                  style={{ width: `${Math.min(100, Math.max(0, currentProgress))}%` }}
                />
              </div>
            </CardHeader>

            {isDemo && (
              <CardContent className="p-5">
                {!hasAnyEvent ? (
                  <div className="space-y-2.5">
                    <p className="text-xs text-[#94a3b8]">Waiting for first event…</p>
                    {CANONICAL_STAGES.map((stage) => (
                      <Skeleton key={stage} className="h-9 w-full bg-[#162033]" />
                    ))}
                  </div>
                ) : (
                  <ul className="space-y-2">
                    {CANONICAL_STAGES.map((stage, idx) => {
                      const isDone =
                        job.status === 'completed' ||
                        (currentStageIdx >= 0 && idx < currentStageIdx)
                      const isActive =
                        job.status === 'running' &&
                        (currentStageIdx >= 0 ? idx === currentStageIdx : idx === 0)

                      return (
                        <li
                          key={stage}
                          className={cn(
                            'flex items-center justify-between rounded-lg border px-3.5 py-2.5 text-xs',
                            isActive
                              ? 'border-[#22d3ee]/40 bg-[#22d3ee]/10 text-[#f8fafc]'
                              : 'border-[#1e293b] bg-[#090d16] text-[#94a3b8]',
                          )}
                        >
                          <span className="flex items-center gap-2.5 font-medium">
                            {isDone ? (
                              <CheckCircle2
                                className="h-4 w-4 text-[#34d399]"
                                aria-label="Completed"
                              />
                            ) : isActive ? (
                              <Loader2
                                className="h-4 w-4 animate-spin text-[#22d3ee]"
                                aria-label="Active"
                              />
                            ) : (
                              <Circle className="h-4 w-4 text-[#334155]" aria-label="Pending" />
                            )}
                            <span className={isDone || isActive ? 'text-[#f8fafc]' : ''}>
                              {stage}
                            </span>
                          </span>
                          <span className="font-mono text-[11px] tabular-nums">
                            {stageDurations[stage] ??
                              (isDone ? 'done' : isActive ? 'running' : '—')}
                          </span>
                        </li>
                      )
                    })}
                  </ul>
                )}
              </CardContent>
            )}
          </Card>

          <Card className="border-[#1e293b] bg-[#0f172a]">
            <CardHeader className="flex flex-row items-center justify-between border-b border-[#1e293b] px-5 py-3.5">
              <CardTitle className="text-sm font-semibold text-[#f8fafc]">
                Live Log Stream ({socketLogCount} live)
              </CardTitle>
              {!autoScroll ? (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    setAutoScroll(true)
                    if (logContainerRef.current) {
                      logContainerRef.current.scrollTop = logContainerRef.current.scrollHeight
                    }
                  }}
                  className="h-7 border-[#1e293b] bg-[#090d16] text-xs text-[#22d3ee] hover:bg-[#162033]"
                >
                  <ArrowDown className="mr-1 h-3 w-3" aria-hidden="true" />
                  Resume scroll
                </Button>
              ) : (
                <span className="font-mono text-[11px] text-[#94a3b8]">auto-scroll</span>
              )}
            </CardHeader>
            <CardContent className="p-0">
              <div
                ref={logContainerRef}
                onScroll={handleLogScroll}
                className="h-[320px] overflow-y-auto bg-[#0b1120] p-4 font-mono text-xs leading-relaxed"
              >
                {eventsQuery.error && <p>Event history unavailable</p>}
                {allLogs.length === 0 && !eventsQuery.error ? (
                  <p className="text-[#94a3b8]">Waiting for first event…</p>
                ) : (
                  allLogs.map((entry, idx) => (
                    <div
                      key={`${entry.timestamp}-${idx}`}
                      className={cn(
                        'py-0.5',
                        entry.level === 'error'
                          ? 'text-[#ef4444]'
                          : entry.level === 'warn'
                            ? 'text-[#fbbf24]'
                            : 'text-[#94a3b8]',
                      )}
                    >
                      <span className="text-[#334155]">[{entry.scanner}]</span> {entry.message}
                    </div>
                  ))
                )}
              </div>
            </CardContent>
          </Card>
        </div>

        <div className="lg:col-span-4">
          <Card className="border-[#1e293b] bg-[#0f172a]">
            <CardHeader className="flex flex-row items-center justify-between border-b border-[#1e293b] px-5 py-4">
              <CardTitle className="text-sm font-semibold text-[#f8fafc]">
                Project findings
              </CardTitle>
              <Badge
                variant="outline"
                className="border-[#334155] bg-[#090d16] font-mono text-xs text-[#f8fafc] tabular-nums"
              >
                {findingsAvailable ? allFindings.length : '—'}
              </Badge>
            </CardHeader>
            <CardContent className="space-y-2.5 p-4">
              {!findingsAvailable ? (
                <p role="status" className="text-sm text-[#94a3b8]">
                  {findingsStatus}
                </p>
              ) : (
                findingsBySeverity.map(({ severity, items }) => {
                  const expanded = Boolean(expandedSeverities[severity])
                  return (
                    <div
                      key={severity}
                      className="overflow-hidden rounded-lg border border-[#1e293b] bg-[#090d16]"
                    >
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedSeverities((prev) => ({
                            ...prev,
                            [severity]: !prev[severity],
                          }))
                        }
                        className="flex w-full items-center justify-between px-3 py-2.5 text-left hover:bg-[#162033]/60"
                      >
                        <SeverityBadge severity={severity} />
                        <span className="flex items-center gap-2 font-mono text-xs font-semibold text-[#f8fafc] tabular-nums">
                          {items.length}
                          {expanded ? (
                            <ChevronDown
                              className="h-3.5 w-3.5 text-[#94a3b8]"
                              aria-hidden="true"
                            />
                          ) : (
                            <ChevronRight
                              className="h-3.5 w-3.5 text-[#94a3b8]"
                              aria-hidden="true"
                            />
                          )}
                        </span>
                      </button>

                      {expanded ? (
                        <div className="border-t border-[#1e293b] px-3 py-2">
                          {items.length === 0 ? (
                            <p className="text-xs text-[#94a3b8]">No findings at this severity.</p>
                          ) : (
                            <ul className="space-y-2">
                              {items.map((finding) => (
                                <li key={finding.id} className="text-xs">
                                  <Link
                                    to={`/findings/${finding.id}`}
                                    className="block font-medium text-[#f8fafc] hover:text-[#22d3ee]"
                                  >
                                    {finding.title}
                                  </Link>
                                  <span className="font-mono text-[11px] text-[#94a3b8]">
                                    {finding.component}
                                  </span>
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                      ) : null}
                    </div>
                  )
                })
              )}
            </CardContent>
          </Card>
        </div>
      </div>

      <ConfirmDialog
        open={abortOpen}
        onOpenChange={setAbortOpen}
        title="Abort Running Scan"
        description={`This will request cancellation of scan ${job.id}. Resource cleanup may still be pending after the job is aborted.`}
        confirmText={job.id}
        confirmLabel="Abort Scan"
        destructive
        loading={aborting}
        onConfirm={handleAbort}
      />
    </div>
  )
}
