import { ImportedFindings } from './ImportedFindings'
import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Search, ShieldAlert } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'

import { EmptyState } from '@/components/shared/EmptyState'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { LoadingSkeleton } from '@/components/shared/LoadingSkeleton'
import { PageHeader } from '@/components/shared/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { AssignFindingDialog } from '@/features/findings/components/AssignFindingDialog'
import { FindingsTable } from '@/features/findings/components/FindingsTable'
import { useDebounce } from '@/hooks/useDebounce'
import { queryKeys } from '@/lib/query-keys'
import { cn } from '@/lib/utils'
import { isDemo } from '@/mocks/demo-data'
import { findingsService } from '@/services/findings.service'
import { projectsService } from '@/services/projects.service'
import type { Finding, FindingSeverity } from '@/types/domain'

const SEVERITY_OPTIONS: Array<{ value: FindingSeverity; label: string }> = [
  { value: 'critical', label: 'Critical' },
  { value: 'high', label: 'High' },
  { value: 'medium', label: 'Medium' },
  { value: 'low', label: 'Low' },
  { value: 'info', label: 'Info' },
]

export function FindingsPage() {
  return isDemo ? <DemoFindingsPage /> : <ImportedFindings />
}

function DemoFindingsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const projectFilter = searchParams.get('projectId') ?? 'all'
  const setProjectFilter = (id: string) => {
    const params = new URLSearchParams(searchParams)
    if (id === 'all') params.delete('projectId')
    else params.set('projectId', id)
    setSearchParams(params, { replace: true })
  }

  const [search, setSearch] = useState('')
  const [selectedSeverities, setSelectedSeverities] = useState<FindingSeverity[]>([])
  const [statusFilter, setStatusFilter] = useState<string>('all')
  const [scannerFilter, setScannerFilter] = useState<string>('all')
  const [assignTarget, setAssignTarget] = useState<Finding | null>(null)

  const debouncedSearch = useDebounce(search, 200)

  const findingsQuery = useQuery({
    queryKey: queryKeys.findings.list(),
    queryFn: () => findingsService.list(),
  })

  const projectsQuery = useQuery({
    queryKey: queryKeys.projects.list(),
    queryFn: () => projectsService.list(),
  })

  const findings = useMemo(() => findingsQuery.data ?? [], [findingsQuery.data])
  const projects = useMemo(() => projectsQuery.data ?? [], [projectsQuery.data])

  const projectNames = useMemo(() => new Map(projects.map((p) => [p.id, p.name])), [projects])

  const scannerOptions = useMemo(
    () => Array.from(new Set(findings.map((f) => f.scanner))).sort(),
    [findings],
  )

  const openCount = useMemo(
    () => findings.filter((f) => f.status === 'open' || f.status === 'in_remediation').length,
    [findings],
  )

  const filteredFindings = useMemo(() => {
    const q = debouncedSearch.trim().toLowerCase()
    return findings.filter((f) => {
      if (q) {
        const matchesTitle = f.title.toLowerCase().includes(q)
        const matchesComponent = f.component.toLowerCase().includes(q)
        const matchesId = f.id.toLowerCase().includes(q)
        if (!matchesTitle && !matchesComponent && !matchesId) return false
      }
      if (selectedSeverities.length > 0 && !selectedSeverities.includes(f.severity)) return false
      if (projectFilter !== 'all' && f.projectId !== projectFilter) return false
      if (scannerFilter !== 'all' && f.scanner !== scannerFilter) return false

      if (statusFilter === 'open' && f.status !== 'open') return false
      if (statusFilter === 'fixed' && f.status !== 'fixed') return false
      if (statusFilter === 'accepted_risk' && f.status !== 'accepted_risk') return false
      if (statusFilter === 'confirmed' && f.confidence !== 'confirmed') return false
      if (statusFilter === 'potential' && f.confidence !== 'potential') return false
      if (statusFilter === 'regression' && f.regressed !== true) return false

      return true
    })
  }, [findings, debouncedSearch, selectedSeverities, projectFilter, scannerFilter, statusFilter])

  const summaryCounts = useMemo(() => {
    const counts: Record<FindingSeverity, number> = {
      critical: 0,
      high: 0,
      medium: 0,
      low: 0,
      info: 0,
    }
    for (const f of filteredFindings) {
      counts[f.severity] += 1
    }
    return counts
  }, [filteredFindings])

  const toggleSeverity = (sev: FindingSeverity) => {
    setSelectedSeverities((prev) =>
      prev.includes(sev) ? prev.filter((s) => s !== sev) : [...prev, sev],
    )
  }

  if (projectsQuery.isLoading || findingsQuery.isLoading) {
    return <LoadingSkeleton variant="table-row" count={6} columns={7} />
  }
  if (projectsQuery.error || (projectFilter !== 'all' && !projectNames.has(projectFilter))) {
    return (
      <ErrorPanel
        title="Project unavailable"
        error={projectsQuery.error}
        onRetry={() => {
          setProjectFilter('all')
          void projectsQuery.refetch()
        }}
      />
    )
  }
  if (!findingsQuery.isSuccess) {
    return (
      <ErrorPanel
        title="Findings unavailable"
        code="FINDINGS_FETCH_FAILED"
        error={findingsQuery.error}
        onRetry={() => void findingsQuery.refetch()}
      />
    )
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Findings"
        subtitle="Normalized vulnerabilities discovered by isolated assessment workers."
        actions={
          <div className="flex items-center gap-2">
            {isDemo ? (
              <Badge className="border border-[#ef4444]/40 bg-[#ef4444]/15 px-2.5 py-1 text-xs font-semibold uppercase tracking-wider text-[#ef4444]">
                DEMO
              </Badge>
            ) : null}
            <Badge
              variant="outline"
              className="border-[#22d3ee]/40 bg-[#22d3ee]/10 px-3 py-1 font-mono text-xs font-semibold text-[#22d3ee] tabular-nums"
            >
              {openCount} open
            </Badge>
          </div>
        }
      />

      <div className="space-y-3 rounded-xl border border-[#1e293b] bg-[#0f172a] p-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative min-w-[220px] flex-1 sm:max-w-xs">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#94a3b8]"
              aria-hidden="true"
            />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search title, endpoint, ID..."
              aria-label="Search findings"
              className="border-[#1e293b] bg-[#090d16] pl-9 text-sm text-[#f8fafc] focus-visible:ring-[#22d3ee]"
            />
          </div>

          <Select value={statusFilter} onValueChange={setStatusFilter}>
            <SelectTrigger
              aria-label="Filter by status or confidence"
              className="w-[165px] border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc]"
            >
              <SelectValue placeholder="Status" />
            </SelectTrigger>
            <SelectContent className="border-[#1e293b] bg-[#0f172a] text-[#f8fafc]">
              <SelectItem value="all">All Statuses</SelectItem>
              <SelectItem value="open">Open</SelectItem>
              <SelectItem value="confirmed">Confirmed</SelectItem>
              <SelectItem value="potential">Potential</SelectItem>
              <SelectItem value="fixed">Fixed</SelectItem>
              <SelectItem value="accepted_risk">Accepted Risk</SelectItem>
              <SelectItem value="regression">Regression</SelectItem>
            </SelectContent>
          </Select>

          <Select value={projectFilter} onValueChange={setProjectFilter}>
            <SelectTrigger
              aria-label="Filter by project"
              className="w-[180px] border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc]"
            >
              <SelectValue placeholder="Project" />
            </SelectTrigger>
            <SelectContent className="border-[#1e293b] bg-[#0f172a] text-[#f8fafc]">
              <SelectItem value="all">All Projects</SelectItem>
              {projects.map((p) => (
                <SelectItem key={p.id} value={p.id}>
                  {p.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select value={scannerFilter} onValueChange={setScannerFilter}>
            <SelectTrigger
              aria-label="Filter by scanner"
              className="w-[155px] border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc]"
            >
              <SelectValue placeholder="Scanner" />
            </SelectTrigger>
            <SelectContent className="border-[#1e293b] bg-[#0f172a] text-[#f8fafc]">
              <SelectItem value="all">All Scanners</SelectItem>
              {scannerOptions.map((s) => (
                <SelectItem key={s} value={s}>
                  {s}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div
          className="flex flex-wrap items-center gap-1.5"
          role="group"
          aria-label="Severity chips"
        >
          {SEVERITY_OPTIONS.map((opt) => {
            const active = selectedSeverities.includes(opt.value)
            return (
              <button
                key={opt.value}
                type="button"
                onClick={() => toggleSeverity(opt.value)}
                className={cn(
                  'rounded-full border px-3 py-1 text-xs font-medium transition-colors',
                  active
                    ? 'border-[#22d3ee]/50 bg-[#22d3ee]/15 text-[#22d3ee]'
                    : 'border-[#1e293b] bg-[#090d16] text-[#94a3b8] hover:text-[#f8fafc]',
                )}
              >
                {opt.label}
              </button>
            )
          })}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-[#1e293b] bg-[#0f172a] px-4 py-2.5 text-xs font-medium tabular-nums">
        <span className="text-[#ef4444]">{summaryCounts.critical} Critical</span>
        <span className="text-[#334155]">·</span>
        <span className="text-[#fbbf24]">{summaryCounts.high} High</span>
        <span className="text-[#334155]">·</span>
        <span className="text-[#22d3ee]">{summaryCounts.medium} Medium</span>
        <span className="text-[#334155]">·</span>
        <span className="text-[#34d399]">{summaryCounts.low} Low</span>
      </div>

      {filteredFindings.length === 0 ? (
        <EmptyState
          icon={ShieldAlert}
          title="No findings match current filters"
          description="Clear or adjust your filter criteria to inspect normalized findings."
          action={
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                setSearch('')
                setSelectedSeverities([])
                setStatusFilter('all')
                setProjectFilter('all')
                setScannerFilter('all')
              }}
              className="border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033]"
            >
              Reset filters
            </Button>
          }
        />
      ) : (
        <FindingsTable
          findings={filteredFindings}
          projectNames={projectNames}
          onAssign={(f) => setAssignTarget(f)}
        />
      )}

      <AssignFindingDialog
        finding={assignTarget}
        open={Boolean(assignTarget)}
        onOpenChange={(open) => {
          if (!open) setAssignTarget(null)
        }}
      />
    </div>
  )
}
