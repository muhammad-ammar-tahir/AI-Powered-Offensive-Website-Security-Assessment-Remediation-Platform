import { ImportMetrics } from './components/ImportMetrics'
import { Bell, FolderPlus, Plus } from 'lucide-react'
import { Link } from 'react-router-dom'

import { EmptyState } from '@/components/shared/EmptyState'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { LoadingSkeleton } from '@/components/shared/LoadingSkeleton'
import { PageHeader } from '@/components/shared/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { AuthorizedProjectsTable } from '@/features/dashboard/components/AuthorizedProjectsTable'
import { DashboardKpiRow } from '@/features/dashboard/components/DashboardKpiRow'
import { FindingsBySeverityCard } from '@/features/dashboard/components/FindingsBySeverityCard'
import { RecentScanActivityCard } from '@/features/dashboard/components/RecentScanActivityCard'
import { useDashboardData } from '@/features/dashboard/hooks/useDashboardData'
import { isDemo } from '@/mocks/demo-data'

export function DashboardPage() {
  const { projects, scans, findings, scopeByProjectId, isLoading, error, refetchAll } =
    useDashboardData()

  return (
    <div className="space-y-6">
      <PageHeader
        title="Security Operations Overview"
        subtitle="Controlled assessments across authorized application scope."
        actions={
          <>
            {isDemo ? (
              <Badge className="border border-[#ef4444]/40 bg-[#ef4444]/15 px-2.5 py-1 text-xs font-semibold uppercase tracking-wider text-[#ef4444]">
                DEMO
              </Badge>
            ) : null}

            <Button
              disabled
              title="Notifications unavailable"
              type="button"
              variant="outline"
              size="icon"
              aria-label="Assessment notifications"
              className="relative h-9 w-9 border-[#1e293b] bg-[#0f172a] text-[#94a3b8] hover:bg-[#162033] hover:text-[#f8fafc]"
            >
              <Bell className="h-4 w-4" aria-hidden="true" />
              {findings?.some((f) => f.severity === 'critical' && f.status === 'open') ? (
                <span
                  className="absolute right-2 top-2 h-2 w-2 rounded-full bg-[#22d3ee]"
                  aria-hidden="true"
                />
              ) : null}
            </Button>

            <Button
              asChild
              className="bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
            >
              <Link to="/projects/new">
                <Plus className="mr-1.5 h-4 w-4" aria-hidden="true" />
                New Assessment
              </Link>
            </Button>
          </>
        }
      />

      {isLoading ? (
        <div className="space-y-6">
          <LoadingSkeleton variant="card" count={4} />
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <div className="lg:col-span-7">
              <LoadingSkeleton variant="table-row" count={4} columns={4} />
            </div>
            <div className="lg:col-span-5">
              <LoadingSkeleton variant="table-row" count={4} columns={2} />
            </div>
          </div>
          <LoadingSkeleton variant="table-row" count={4} columns={6} />
        </div>
      ) : error ? (
        <ErrorPanel
          title="Unable to load security operations data"
          code="DASHBOARD_FETCH_FAILED"
          error={error}
          onRetry={refetchAll}
        />
      ) : projects.length === 0 ? (
        <EmptyState
          icon={FolderPlus}
          title="No projects registered yet"
          description="Register a deployed target and approve its authorized scope before running controlled assessments."
          action={
            <Button
              asChild
              className="bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
            >
              <Link to="/projects/new">Register your first project</Link>
            </Button>
          }
        />
      ) : (
        <div className="space-y-6">
          <DashboardKpiRow projects={projects} scans={scans} findings={findings} />
          {!isDemo && <ImportMetrics projects={projects} />}

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <div className="lg:col-span-7">
              <RecentScanActivityCard scans={scans} projects={projects} />
            </div>
            <div className="lg:col-span-5">
              {findings ? (
                <FindingsBySeverityCard findings={findings} />
              ) : (
                <ErrorPanel title="Findings unavailable" onRetry={refetchAll} />
              )}
            </div>
          </div>

          <AuthorizedProjectsTable
            projects={projects}
            findings={findings}
            scopeByProjectId={scopeByProjectId}
          />
        </div>
      )}
    </div>
  )
}
