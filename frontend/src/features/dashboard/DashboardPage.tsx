import { AlertTriangle, Bell, FolderPlus, Plus, RotateCcw } from 'lucide-react'
import { Link } from 'react-router-dom'

import { EmptyState } from '@/components/shared/EmptyState'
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
              type="button"
              variant="outline"
              size="icon"
              aria-label="Assessment notifications"
              className="relative h-9 w-9 border-[#1e293b] bg-[#0f172a] text-[#94a3b8] hover:bg-[#162033] hover:text-[#f8fafc]"
            >
              <Bell className="h-4 w-4" aria-hidden="true" />
              {findings.some((f) => f.severity === 'critical' && f.status === 'open') ? (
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
          <div className="grid gap-5 lg:grid-cols-12">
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
        <div
          role="alert"
          className="flex flex-col items-center justify-center rounded-xl border border-[#ef4444]/40 bg-[#0f172a] px-6 py-10 text-center"
        >
          <div className="flex h-11 w-11 items-center justify-center rounded-lg border border-[#ef4444]/40 bg-[#ef4444]/15 text-[#ef4444]">
            <AlertTriangle className="h-5 w-5" aria-hidden="true" />
          </div>
          <h2 className="mt-4 text-base font-semibold text-[#f8fafc]">
            Unable to load security operations data
          </h2>
          <p className="mt-1 text-sm text-[#94a3b8]">
            Error code: <span className="font-mono">DASHBOARD_FETCH_FAILED</span>
          </p>
          <Button
            type="button"
            onClick={refetchAll}
            className="mt-5 bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
          >
            <RotateCcw className="mr-1.5 h-4 w-4" aria-hidden="true" />
            Retry
          </Button>
        </div>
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

          <div className="grid gap-5 lg:grid-cols-12">
            <div className="lg:col-span-7">
              <RecentScanActivityCard scans={scans} projects={projects} />
            </div>
            <div className="lg:col-span-5">
              <FindingsBySeverityCard findings={findings} />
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
