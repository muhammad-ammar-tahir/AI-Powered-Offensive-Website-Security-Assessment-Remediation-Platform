import { useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, CheckCircle2, Eye, FilePlus2, RefreshCw } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/shared/ConfirmDialog'
import { EmptyState } from '@/components/shared/EmptyState'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { LoadingSkeleton } from '@/components/shared/LoadingSkeleton'
import { PageHeader } from '@/components/shared/PageHeader'
import { SeverityBadge } from '@/components/shared/SeverityBadge'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { queryKeys } from '@/lib/query-keys'
import { cn } from '@/lib/utils'
import { isDemo } from '@/mocks/demo-data'
import { findingsService } from '@/services/findings.service'
import { projectsService } from '@/services/projects.service'
import { scansService } from '@/services/scans.service'
import { reportsService } from '@/services/reports.service'
import type { RetestDiffItem } from '@/types/domain'

import { BatchComparison } from './BatchComparison'

export function RetestPage() {
  return isDemo ? <DemoRetestPage /> : <BatchComparison />
}

function DemoRetestPage() {
  const { projectId: requested, jobId } = useParams()
  const projects = useQuery({
    queryKey: queryKeys.projects.list(),
    queryFn: () => projectsService.list(),
  })
  const job = useQuery({
    queryKey: queryKeys.scans.detail(jobId ?? ''),
    queryFn: () => scansService.getById(jobId ?? ''),
    enabled: Boolean(jobId),
  })
  const id = jobId ? job.data?.projectId : requested
  const projectId = projects.data?.find((p) => p.id === id)?.id
  const invalid = Boolean((jobId || requested) && !projectId)
  const navigate = useNavigate()
  const queryClient = useQueryClient()

  const [onlyChanges, setOnlyChanges] = useState(false)
  const [confirmTarget, setConfirmTarget] = useState<RetestDiffItem | null>(null)
  const [confirming, setConfirming] = useState(false)
  const [generatingReport, setGeneratingReport] = useState(false)

  const diffQuery = useQuery({
    queryKey: queryKeys.findings.retestDiff(projectId),
    queryFn: () => findingsService.getRetestDiff(projectId),
    enabled: !invalid && projects.isSuccess && Boolean(projects.data.length),
  })

  const diffs = useMemo(
    () =>
      diffQuery.data?.filter((item) =>
        projectId
          ? item.projectId === projectId
          : projects.data?.some((p) => p.id === item.projectId),
      ) ?? [],
    [diffQuery.data, projects.data, projectId],
  )

  const reportProject = projectId ?? (projects.data?.length === 1 ? projects.data[0].id : undefined)

  const visibleDiffs = useMemo(
    () => (onlyChanges ? diffs.filter((d) => d.changed) : diffs),
    [diffs, onlyChanges],
  )

  const fixedCount = diffs.filter((d) => d.diffState === 'fixed').length
  const unresolvedCount = diffs.filter((d) => d.diffState === 'unresolved').length
  const regressedCount = diffs.filter((d) => d.diffState === 'regressed').length
  const acceptedCount = diffs.filter((d) => d.diffState === 'accepted_risk').length

  const donutData = [
    { name: 'Fixed', value: fixedCount, color: '#34d399' },
    { name: 'Open / Regressed', value: unresolvedCount + regressedCount, color: '#ef4444' },
  ]

  const handleConfirmFix = async () => {
    if (!confirmTarget) return
    setConfirming(true)
    try {
      const updated = await findingsService.updateStatus(confirmTarget.findingId, 'fixed')
      if (updated.id !== confirmTarget.findingId || updated.status !== 'fixed') {
        throw new Error('Fix was not confirmed')
      }
      await queryClient.invalidateQueries({ queryKey: queryKeys.findings.all })
      toast.success(`Confirmed fix for ${confirmTarget.findingId}`)
      setConfirmTarget(null)
    } catch {
      toast.error('Failed to confirm fix')
    } finally {
      setConfirming(false)
    }
  }

  const handleGenerateVerificationReport = async () => {
    if (!reportProject || !diffs.length) return
    setGeneratingReport(true)
    try {
      const report = await reportsService.generate({
        projectId: reportProject,
        type: 'technical',
        title: 'Verification & Retest Summary Report',
        dateRange: new Date().toISOString().slice(0, 10),
      })
      toast.success(
        report.status === 'ready' ? 'Verification report ready' : 'Verification report queued',
      )
      navigate('/reports')
    } catch {
      toast.error('Failed to generate verification report')
    } finally {
      setGeneratingReport(false)
    }
  }

  if (projects.isLoading || job.isLoading) return <LoadingSkeleton variant="card" count={2} />
  if (jobId && (job.error || job.data?.id !== jobId)) {
    return (
      <ErrorPanel title="Scan unavailable" error={job.error} onRetry={() => void job.refetch()} />
    )
  }
  if (projects.error || invalid) {
    return (
      <ErrorPanel
        title="Project unavailable"
        error={projects.error}
        onRetry={() => void projects.refetch()}
      />
    )
  }
  if (!projects.data?.length) {
    return (
      <EmptyState
        icon={RefreshCw}
        title="No authorized projects"
        description="Retesting requires an authorized project."
      />
    )
  }

  const tiles = [
    {
      label: 'Fixed',
      count: fixedCount,
      delta: `+${fixedCount} vs baseline`,
      classes: 'border-[#34d399]/30 text-[#34d399]',
    },
    {
      label: 'Unresolved',
      count: unresolvedCount,
      delta: `${unresolvedCount} remaining open`,
      classes: 'border-[#fbbf24]/30 text-[#fbbf24]',
    },
    {
      label: 'Regressed',
      count: regressedCount,
      delta: regressedCount > 0 ? `+${regressedCount} reopened` : '0 reopened',
      classes: 'border-[#ef4444]/30 text-[#ef4444]',
    },
    {
      label: 'Accepted Risk',
      count: acceptedCount,
      delta: `${acceptedCount} documented`,
      classes: 'border-[#334155] text-[#94a3b8]',
    },
  ]

  return (
    <div className="space-y-6">
      <PageHeader
        title="Retest & Verification"
        subtitle="Backend scanner comparison between baseline and latest verification pass."
        actions={
          <div className="flex items-center gap-2.5">
            {isDemo ? (
              <Badge className="border border-[#ef4444]/40 bg-[#ef4444]/15 px-2.5 py-1 text-xs font-semibold uppercase tracking-wider text-[#ef4444]">
                DEMO
              </Badge>
            ) : null}
            <div className="flex items-center gap-2.5 rounded-lg border border-[#1e293b] bg-[#0f172a] px-3 py-1.5">
              <Switch
                id="show-only-changes"
                checked={onlyChanges}
                onCheckedChange={setOnlyChanges}
              />
              <Label htmlFor="show-only-changes" className="cursor-pointer text-xs text-[#f8fafc]">
                Show only changes
              </Label>
            </div>
          </div>
        }
      />

      {diffQuery.isLoading ? (
        <div className="space-y-6">
          <LoadingSkeleton variant="card" count={4} />
          <LoadingSkeleton variant="table-row" count={5} columns={5} />
        </div>
      ) : diffQuery.error ? (
        <ErrorPanel
          title="Retesting unavailable"
          code="RETEST_DIFF_FETCH_FAILED"
          error={diffQuery.error}
          onRetry={() => void diffQuery.refetch()}
        />
      ) : !diffs.length ? (
        <EmptyState
          icon={RefreshCw}
          title="No comparison available"
          description="A baseline and a verification result are required."
        />
      ) : (
        <>
          <section
            aria-label="Verification status totals"
            className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4"
          >
            {tiles.map((tile) => (
              <Card key={tile.label} className={cn('bg-[#0f172a]', tile.classes)}>
                <CardContent className="p-5">
                  <p className="text-xs font-medium text-[#94a3b8]">{tile.label}</p>
                  <p className="mt-2 text-3xl font-bold tabular-nums">{tile.count}</p>
                  <p className="mt-1 text-xs text-[#94a3b8] tabular-nums">{tile.delta}</p>
                </CardContent>
              </Card>
            ))}
          </section>

          <div className="grid gap-5 lg:grid-cols-12">
            <div className="overflow-hidden rounded-xl border border-[#1e293b] bg-[#0f172a] lg:col-span-8">
              {visibleDiffs.length === 0 ? (
                <EmptyState
                  icon={RefreshCw}
                  title="No verification changes"
                  description="Toggle off 'Show only changes' to inspect unchanged findings."
                  className="border-0"
                />
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow className="border-[#1e293b] hover:bg-transparent">
                      <TableHead className="px-4 text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                        Finding Title
                      </TableHead>
                      <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                        Baseline → Current
                      </TableHead>
                      <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                        Severity
                      </TableHead>
                      <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                        Verification Note
                      </TableHead>
                      <TableHead className="px-4 text-right text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                        Actions
                      </TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {visibleDiffs.map((row) => {
                      const isRegressed = row.diffState === 'regressed'
                      const isFixed = row.diffState === 'fixed'
                      const isUnresolved = row.diffState === 'unresolved'

                      return (
                        <TableRow
                          key={row.findingId}
                          className={cn(
                            'border-[#1e293b]',
                            isRegressed
                              ? 'bg-[#ef4444]/8 hover:bg-[#ef4444]/12'
                              : 'hover:bg-[#162033]/40',
                          )}
                        >
                          <TableCell className="px-4 py-3.5">
                            <Link
                              to={`/findings/${row.findingId}`}
                              className="font-medium text-[#f8fafc] hover:text-[#22d3ee]"
                            >
                              {row.title}
                            </Link>
                          </TableCell>
                          <TableCell>
                            <div className="flex flex-wrap items-center gap-1.5 text-xs font-medium">
                              <span
                                className={cn(
                                  'inline-flex items-center gap-1.5',
                                  isFixed
                                    ? 'text-[#34d399]'
                                    : isRegressed
                                      ? 'text-[#ef4444]'
                                      : isUnresolved
                                        ? 'text-[#fbbf24]'
                                        : 'text-[#94a3b8]',
                                )}
                              >
                                {row.baselineStatus}
                                <ArrowRight className="h-3 w-3" aria-hidden="true" />
                                {row.currentStatus}
                              </span>
                              {isRegressed ? (
                                <Badge className="border border-[#ef4444]/50 bg-[#ef4444]/20 px-1.5 py-0 text-[10px] font-semibold uppercase text-[#ef4444]">
                                  REGRESSED
                                </Badge>
                              ) : null}
                            </div>
                          </TableCell>
                          <TableCell>
                            <SeverityBadge severity={row.severity} />
                          </TableCell>
                          <TableCell className="max-w-xs text-xs text-[#94a3b8]">
                            {row.verificationNote}
                          </TableCell>
                          <TableCell className="px-4 text-right">
                            <div className="inline-flex items-center gap-2">
                              <Button
                                asChild
                                size="sm"
                                variant="outline"
                                className="h-8 border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033]"
                              >
                                <Link to={`/findings/${row.findingId}`}>
                                  <Eye className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                                  View evidence
                                </Link>
                              </Button>
                              <Button
                                type="button"
                                size="sm"
                                disabled={isFixed}
                                onClick={() => setConfirmTarget(row)}
                                className="h-8 bg-[#22d3ee] text-xs font-semibold text-[#090d16] hover:bg-[#22d3ee]/90 disabled:opacity-40"
                              >
                                <CheckCircle2 className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                                Confirm Fix
                              </Button>
                            </div>
                          </TableCell>
                        </TableRow>
                      )
                    })}
                  </TableBody>
                </Table>
              )}
            </div>

            <Card className="border-[#1e293b] bg-[#0f172a] lg:col-span-4">
              <CardHeader className="border-b border-[#1e293b] px-5 py-4">
                <CardTitle className="text-sm font-semibold text-[#f8fafc]">
                  Verification summary
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-4 p-5">
                <div className="h-48 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={donutData}
                        dataKey="value"
                        nameKey="name"
                        innerRadius={48}
                        outerRadius={72}
                        paddingAngle={3}
                        isAnimationActive={false}
                      >
                        {donutData.map((entry) => (
                          <Cell key={entry.name} fill={entry.color} />
                        ))}
                      </Pie>
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#090d16',
                          borderColor: '#1e293b',
                          borderRadius: '8px',
                          color: '#f8fafc',
                          fontSize: '12px',
                        }}
                      />
                    </PieChart>
                  </ResponsiveContainer>
                </div>

                <div className="space-y-2 text-xs">
                  {donutData.map((entry) => (
                    <div key={entry.name} className="flex items-center justify-between">
                      <span className="flex items-center gap-2 text-[#f8fafc]">
                        <span
                          className="h-2.5 w-2.5 rounded-full"
                          style={{ backgroundColor: entry.color }}
                          aria-hidden="true"
                        />
                        {entry.name}
                      </span>
                      <span className="font-mono text-[#94a3b8] tabular-nums">{entry.value}</span>
                    </div>
                  ))}
                </div>

                <Button
                  type="button"
                  disabled={generatingReport || !reportProject}
                  onClick={() => void handleGenerateVerificationReport()}
                  className="w-full bg-[#22d3ee] text-xs font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
                >
                  <FilePlus2 className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                  {!reportProject
                    ? 'Open a single project to generate a report'
                    : generatingReport
                      ? 'Queueing...'
                      : 'Generate verification report'}
                </Button>
              </CardContent>
            </Card>
          </div>
        </>
      )}

      {confirmTarget ? (
        <ConfirmDialog
          open={Boolean(confirmTarget)}
          onOpenChange={(open) => {
            if (!open) setConfirmTarget(null)
          }}
          title="Confirm Finding Remediation"
          description={`Confirm that "${confirmTarget.title}" is verified fixed based on scanner evidence.`}
          confirmText={confirmTarget.title}
          confirmLabel="Confirm Fix"
          destructive={false}
          loading={confirming}
          onConfirm={handleConfirmFix}
        />
      ) : null}
    </div>
  )
}
