import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, CheckCircle2 } from 'lucide-react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'

import { CopyableId } from '@/components/shared/CopyableId'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { LoadingSkeleton } from '@/components/shared/LoadingSkeleton'
import { PageHeader } from '@/components/shared/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { useAuth } from '@/features/auth'
import { Step3Config } from '@/features/projects/wizard/Step3Config'
import { WizardProvider } from '@/features/projects/wizard/wizard-context'
import { RunScanButton } from '@/features/projects/components/RunScanButton'
import { useAuthorizedProjects } from '@/hooks/useProjectQueries'
import { formatDate } from '@/lib/formatters'
import { queryKeys } from '@/lib/query-keys'
import { projectsService } from '@/services/projects.service'

export function ProjectDetailPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const location = useLocation()
  const navigate = useNavigate()
  const { currentUser } = useAuth()
  const canEdit = currentUser?.role === 'head'
  const editing = canEdit && new URLSearchParams(location.search).get('edit') === 'settings'
  const showApprovedBanner = Boolean(
    (location.state as { scopeApprovedBanner?: boolean } | null)?.scopeApprovedBanner,
  )

  const authorized = useAuthorizedProjects()
  const projectQuery = useQuery({
    queryKey: queryKeys.projects.detail(projectId),
    queryFn: () => projectsService.getById(projectId),
    staleTime: 0,
    refetchOnWindowFocus: true,
    refetchInterval: 15_000,
    enabled: Boolean(projectId),
  })

  const scopeQuery = useQuery({
    queryKey: queryKeys.projects.scope(projectId),
    queryFn: () => projectsService.getScope(projectId),
    enabled: Boolean(projectId),
  })

  const configQuery = useQuery({
    queryKey: queryKeys.projects.assessmentConfig(projectId),
    queryFn: () => projectsService.getAssessmentConfig(projectId),
    enabled: Boolean(projectId),
  })

  if (
    !authorized.isFetchedAfterMount ||
    !projectQuery.isFetchedAfterMount ||
    scopeQuery.isLoading ||
    configQuery.isLoading
  ) {
    return (
      <div className="space-y-6">
        <LoadingSkeleton variant="card" count={2} />
        <LoadingSkeleton variant="table-row" count={4} columns={3} />
      </div>
    )
  }

  if (
    authorized.isError ||
    !authorized.data?.some((p) => p.id === projectId) ||
    projectQuery.error ||
    !projectQuery.data
  ) {
    return (
      <ErrorPanel
        title="Project not found"
        code="PROJECT_DETAIL_FETCH_FAILED"
        error={authorized.error ?? projectQuery.error}
        onRetry={() => void Promise.all([authorized.refetch(), projectQuery.refetch()])}
      />
    )
  }

  if (configQuery.error) {
    return (
      <ErrorPanel
        title="Could not load assessment settings"
        code="PROJECT_CONFIG_FETCH_FAILED"
        error={configQuery.error}
        onRetry={() => void configQuery.refetch()}
      />
    )
  }

  const project = projectQuery.data
  const scope = scopeQuery.data
  const assessmentConfig = configQuery.data ?? null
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
            <RunScanButton
              project={project}
              scopeApproved={scopeApproved}
              assessmentConfig={assessmentConfig}
              size="default"
            />
          </>
        }
      />

      <Card className="border-[#1e293b] bg-[#0f172a]">
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle className="text-base text-[#f8fafc]">Assessment settings</CardTitle>
          {canEdit && (
            <Button asChild variant="outline" size="sm">
              <Link to={editing ? location.pathname : '?edit=settings'}>
                {editing ? 'Back to project' : 'Edit assessment settings'}
              </Link>
            </Button>
          )}
        </CardHeader>
        <CardContent className="text-sm text-[#94a3b8]">
          {editing ? (
            <WizardProvider projectId={projectId} saved={assessmentConfig}>
              <Step3Config onSaved={() => navigate(location.pathname, { replace: true })} />
            </WizardProvider>
          ) : assessmentConfig ? (
            <p>
              {assessmentConfig.depth} · {assessmentConfig.profile} ·{' '}
              {assessmentConfig.modules.join(', ')} · {assessmentConfig.concurrency} workers ·{' '}
              {assessmentConfig.durationSeconds} s · {assessmentConfig.rateLimit} req/s
            </p>
          ) : (
            'No assessment settings saved.'
          )}
        </CardContent>
      </Card>

      {showApprovedBanner && scopeApproved ? (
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
