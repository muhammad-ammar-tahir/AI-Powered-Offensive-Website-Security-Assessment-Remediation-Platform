import { useMemo, useState } from 'react'
import { FolderKanban, Plus, Search } from 'lucide-react'
import { Link } from 'react-router-dom'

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
import { ProjectsTable } from '@/features/projects/components/ProjectsTable'
import { useProjectsData } from '@/features/projects/hooks/useProjectsData'
import { useDebounce } from '@/hooks/useDebounce'
import { cn } from '@/lib/utils'
import { isDemo } from '@/mocks/demo-data'
import type { FindingSeverity, ProjectEnvironment, ProjectStatus } from '@/types/domain'

const SEVERITY_FILTERS: Array<{ value: 'all' | FindingSeverity; label: string }> = [
  { value: 'all', label: 'All' },
  { value: 'critical', label: 'Critical' },
  { value: 'high', label: 'High' },
  { value: 'medium', label: 'Medium' },
  { value: 'low', label: 'Low' },
  { value: 'info', label: 'Info' },
]

export function ProjectsPage() {
  const { rows, hasFindingsData, isLoading, error, refetchAll } = useProjectsData()
  const [search, setSearch] = useState('')
  const [envFilter, setEnvFilter] = useState<'all' | ProjectEnvironment>('all')
  const [statusFilter, setStatusFilter] = useState<'all' | ProjectStatus>('all')
  const [severityFilter, setSeverityFilter] = useState<'all' | FindingSeverity>('all')

  const debouncedSearch = useDebounce(search, 200)

  const filteredRows = useMemo(() => {
    const q = debouncedSearch.trim().toLowerCase()
    return rows.filter((row) => {
      if (q) {
        const matchesName = row.project.name.toLowerCase().includes(q)
        const matchesUrl = row.project.url.toLowerCase().includes(q)
        const matchesOwner = row.project.owner.toLowerCase().includes(q)
        if (!matchesName && !matchesUrl && !matchesOwner) return false
      }
      if (envFilter !== 'all' && row.project.environment !== envFilter) return false
      if (statusFilter !== 'all' && row.project.status !== statusFilter) return false
      if (
        severityFilter !== 'all' &&
        row.severityCounts &&
        row.severityCounts[severityFilter] === 0
      )
        return false
      return true
    })
  }, [rows, debouncedSearch, envFilter, statusFilter, severityFilter])

  return (
    <div className="space-y-6">
      <PageHeader
        title="Projects"
        subtitle={
          isLoading || error
            ? undefined
            : `${filteredRows.length} of ${rows.length} projects · ${filteredRows.filter((row) => row.scopeApproved).length} with approved scope`
        }
        actions={
          <>
            {isDemo ? (
              <Badge className="border border-[#ef4444]/40 bg-[#ef4444]/15 px-2.5 py-1 text-xs font-semibold uppercase tracking-wider text-[#ef4444]">
                DEMO
              </Badge>
            ) : null}
            <Button
              asChild
              className="bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
            >
              <Link to="/projects/new/details">
                <Plus className="mr-1.5 h-4 w-4" aria-hidden="true" />
                Register Project
              </Link>
            </Button>
          </>
        }
      />

      <div className="flex flex-col gap-3 rounded-xl border border-[#1e293b] bg-[#0f172a] p-4 xl:flex-row xl:flex-wrap xl:items-center xl:justify-between">
        <div className="flex flex-1 flex-wrap items-center gap-3">
          <div className="relative min-w-[220px] flex-1 sm:max-w-xs">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#94a3b8]"
              aria-hidden="true"
            />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search projects, URLs, owners..."
              aria-label="Search projects"
              className="border-[#1e293b] bg-[#090d16] pl-9 text-sm text-[#f8fafc] placeholder:text-[#94a3b8]/60 focus-visible:ring-[#22d3ee]"
            />
          </div>

          <Select
            value={envFilter}
            onValueChange={(val) => setEnvFilter(val as 'all' | ProjectEnvironment)}
          >
            <SelectTrigger
              aria-label="Filter by environment"
              className="w-[155px] border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc]"
            >
              <SelectValue placeholder="Environment" />
            </SelectTrigger>
            <SelectContent className="border-[#1e293b] bg-[#0f172a] text-[#f8fafc]">
              <SelectItem value="all">All Environments</SelectItem>
              <SelectItem value="production">Production</SelectItem>
              <SelectItem value="staging">Staging</SelectItem>
              <SelectItem value="development">Development</SelectItem>
            </SelectContent>
          </Select>

          <Select
            value={statusFilter}
            onValueChange={(val) => setStatusFilter(val as 'all' | ProjectStatus)}
          >
            <SelectTrigger
              aria-label="Filter by status"
              className="w-[155px] border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc]"
            >
              <SelectValue placeholder="Status" />
            </SelectTrigger>
            <SelectContent className="border-[#1e293b] bg-[#0f172a] text-[#f8fafc]">
              <SelectItem value="all">All Statuses</SelectItem>
              <SelectItem value="active">Active</SelectItem>
              <SelectItem value="paused">Paused</SelectItem>
              <SelectItem value="pending_scope">Pending Scope</SelectItem>
              <SelectItem value="archived">Archived</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div
          className="flex flex-wrap items-center gap-1.5"
          role="group"
          aria-label="Severity filter"
        >
          {!hasFindingsData && !isLoading && (
            <span className="text-xs text-[#94a3b8]">Findings unavailable</span>
          )}
          {SEVERITY_FILTERS.map((chip) => (
            <button
              key={chip.value}
              disabled={!hasFindingsData}
              type="button"
              onClick={() => setSeverityFilter(chip.value)}
              className={cn(
                'rounded-full border px-3 py-1 text-xs font-medium transition-colors',
                severityFilter === chip.value
                  ? 'border-[#22d3ee]/50 bg-[#22d3ee]/15 text-[#22d3ee]'
                  : 'border-[#1e293b] bg-[#090d16] text-[#94a3b8] hover:text-[#f8fafc]',
              )}
            >
              {chip.label}
            </button>
          ))}
        </div>
      </div>

      {isLoading ? (
        <LoadingSkeleton variant="table-row" count={5} columns={7} />
      ) : error ? (
        <ErrorPanel
          title="Failed to load projects"
          code="PROJECTS_FETCH_FAILED"
          error={error}
          onRetry={refetchAll}
        />
      ) : filteredRows.length === 0 ? (
        <EmptyState
          icon={FolderKanban}
          title="No matching projects"
          description={
            rows.length === 0
              ? 'Register your first deployed target to define authorized scope.'
              : 'Adjust your search or filter criteria to see matching projects.'
          }
          action={
            rows.length === 0 ? (
              <Button
                asChild
                className="bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
              >
                <Link to="/projects/new/details">Register Project</Link>
              </Button>
            ) : undefined
          }
        />
      ) : (
        <ProjectsTable rows={filteredRows} />
      )}
    </div>
  )
}
