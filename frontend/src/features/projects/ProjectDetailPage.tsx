import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, ArrowLeft, CheckCircle2, RotateCcw } from 'lucide-react'
import { Link, useLocation, useParams } from 'react-router-dom'

import { CopyableId } from '@/components/shared/CopyableId'
import { LoadingSkeleton } from '@/components/shared/LoadingSkeleton'
import { PageHeader } from '@/components/shared/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { RunScanButton } from '@/features/projects/components/RunScanButton'
import { formatDate } from '@/lib/formatters'
import { queryKeys } from '@/lib/query-keys'
import { projectsService } from '@/services/projects.service'

export function ProjectDetailPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const location = useLocation()
  const showApprovedBanner = Boolean(
    (location.state as { scopeApprovedBanner?: boolean } | null)?.scopeApprovedBanner,
  )

  const projectQuery = useQuery({
    queryKey: queryKeys.projects.detail(projectId),
    queryFn: () => projectsService.getById(projectId),
    enabled: Boolean(projectId),
  })

  const scopeQuery = useQuery({
    queryKey: queryKeys.projects.scope(projectId),
    queryFn: () => projectsService.getScope(projectId),
    enabled: Boolean(projectId),
  })

  if (projectQuery.isLoading || scopeQuery.isLoading) {
    return (
      <div className="space-y-6">
        <LoadingSkeleton variant="card" count={2} />
        <LoadingSkeleton variant="table-row" count={4} columns={3} />
      </div>
    )
  }

  if (projectQuery.error || !projectQuery.data) {
    return (
      <div
        role="alert"
        className="flex flex-col items-center justify-center rounded-xl border border-[#ef4444]/40 bg-[#0f172a] px-6 py-10 text-center"
      >
        <AlertTriangle className="h-6 w-6 text-[#ef4444]" aria-hidden="true" />
        <h2 className="mt-3 text-base font-semibold text-[#f8fafc]">Project not found</h2>
        <p className="mt-1 font-mono text-xs text-[#94a3b8]">PROJECT_DETAIL_FETCH_FAILED</p>
        <Button
          type="button"
          onClick={() => void projectQuery.refetch()}
          className="mt-4 bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
        >
          <RotateCcw className="mr-1.5 h-4 w-4" aria-hidden="true" />
          Retry
        </Button>
      </div>
    )
  }

  const project = projectQuery.data
  const scope = scopeQuery.data
  const scopeApproved = scope?.approved === true

  return (
    <div className="space-y-6">
      <PageHeader
        title={project.name}
        subtitle={project.url}
        actions={
          <>
            <Button
              asChild
              variant="outline"
              className="border-[#1e293b] bg-[#0f172a] text-xs text-[#f8fafc] hover:bg-[#162033]"
            >
              <Link to="/projects">
                <ArrowLeft className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                Back to Projects
              </Link>
            </Button>
            <RunScanButton project={project} scopeApproved={scopeApproved} size="default" />
          </>
        }
      />

      {showApprovedBanner ? (
        <div
          role="status"
          className="flex items-center gap-2.5 rounded-xl border border-[#34d399]/40 bg-[#34d399]/10 px-4 py-3 text-sm font-medium text-[#34d399]"
        >
          <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>Scope approved. Ready to launch assessment.</span>
        </div>
      ) : null}

      <div className="grid gap-5 lg:grid-cols-2">
        <Card className="border-[#1e293b] bg-[#0f172a]">
          <CardHeader className="border-b border-[#1e293b] px-5 py-4">
            <CardTitle className="text-base font-semibold text-[#f8fafc]">
              Project Metadata
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 p-5 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-[#94a3b8]">Project ID</span>
              <CopyableId value={project.id} label="Project ID" />
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[#94a3b8]">Environment</span>
              <Badge variant="outline" className="capitalize border-[#334155] text-[#f8fafc]">
                {project.environment}
              </Badge>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[#94a3b8]">Owner</span>
              <span className="text-[#f8fafc]">{project.owner}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[#94a3b8]">Created</span>
              <span className="font-mono text-[#94a3b8]">{formatDate(project.createdAt)}</span>
            </div>
          </CardContent>
        </Card>

        <Card className="border-[#1e293b] bg-[#0f172a]">
          <CardHeader className="flex flex-row items-center justify-between border-b border-[#1e293b] px-5 py-4">
            <CardTitle className="text-base font-semibold text-[#f8fafc]">
              Authorized Scope
            </CardTitle>
            <Badge
              variant="outline"
              className={
                scopeApproved
                  ? 'border-[#34d399]/40 bg-[#34d399]/15 text-[#34d399]'
                  : 'border-[#fbbf24]/40 bg-[#fbbf24]/15 text-[#fbbf24]'
              }
            >
              {scopeApproved ? 'Scope Approved' : 'Pending Approval'}
            </Badge>
          </CardHeader>
          <CardContent className="space-y-3 p-5 text-xs">
            <div className="flex items-start justify-between gap-4">
              <span className="text-[#94a3b8]">Domains</span>
              <span className="text-right font-mono text-[#f8fafc]">
                {scope?.domains.join(', ') || '—'}
              </span>
            </div>
            <div className="flex items-start justify-between gap-4">
              <span className="text-[#94a3b8]">CIDRs</span>
              <span className="text-right font-mono text-[#f8fafc]">
                {scope?.cidrs.join(', ') || '—'}
              </span>
            </div>
            <div className="flex items-start justify-between gap-4">
              <span className="text-[#94a3b8]">Ports</span>
              <span className="text-right font-mono text-[#f8fafc]">
                {scope?.ports.join(', ') || '—'}
              </span>
            </div>
            <div className="flex items-start justify-between gap-4">
              <span className="text-[#94a3b8]">Paths</span>
              <span className="text-right font-mono text-[#f8fafc]">
                {scope?.paths.join(', ') || '—'}
              </span>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
