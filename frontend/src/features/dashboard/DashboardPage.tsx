import { ImportMetrics } from './components/ImportMetrics'
import { RefreshCw, FolderPlus, Plus, ShieldQuestion } from 'lucide-react'
import { Link } from 'react-router-dom'

import { EmptyState } from '@/components/shared/EmptyState'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { LoadingSkeleton } from '@/components/shared/LoadingSkeleton'
import { PageHeader } from '@/components/shared/PageHeader'
import { Button } from '@/components/ui/button'
import { AuthorizedProjectsTable } from '@/features/dashboard/components/AuthorizedProjectsTable'
import { DashboardKpiRow } from '@/features/dashboard/components/DashboardKpiRow'
import { FindingsBySeverityCard } from '@/features/dashboard/components/FindingsBySeverityCard'
import { RecentScanActivityCard } from '@/features/dashboard/components/RecentScanActivityCard'
import { useDashboardData } from '@/features/dashboard/hooks/useDashboardData'
import { isDemo } from '@/mocks/demo-data'

export function DashboardPage() {
  const { projects, scans, findings, isLoading, error, refetchAll } = useDashboardData()

  return (
    <div className="space-y-6">
      <PageHeader
        title="Security Operations Overview"
        subtitle="Project access, assessment activity and evidence review."
        actions={
          <>
            <Button
              variant="outline"
              aria-label="Refresh dashboard"
              title="Refresh dashboard"
              disabled={isLoading}
              onClick={refetchAll}
            >
              <RefreshCw aria-hidden="true" />
            </Button>
            <Button
              asChild
              className="bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
            >
              <Link to="/projects/new">
                <Plus className="mr-1.5 h-4 w-4" aria-hidden="true" />
                {import.meta.env.VITE_RELEASE === 'true' ? 'Register Project' : 'New Assessment'}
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
          description="Create a project to organize authorized scope and review saved evidence."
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
                <section className="flex h-full flex-col items-center justify-center rounded-xl border bg-card p-6 text-center">
                  <ShieldQuestion
                    className="mb-3 size-7 text-muted-foreground"
                    aria-hidden="true"
                  />
                  <h2 className="font-semibold">Findings unavailable</h2>
                  <p className="mt-2 max-w-xs text-sm text-muted-foreground">
                    Risk totals require assessment data. Imported evidence is reviewed separately.
                  </p>
                  <div className="mt-4 flex flex-wrap justify-center gap-2">
                    <Button variant="outline" onClick={refetchAll}>
                      Retry
                    </Button>
                    <Button asChild>
                      <Link to="/findings">Review imports</Link>
                    </Button>
                  </div>
                </section>
              )}
            </div>
          </div>

          <AuthorizedProjectsTable projects={projects} findings={findings} />
        </div>
      )}
    </div>
  )
}
