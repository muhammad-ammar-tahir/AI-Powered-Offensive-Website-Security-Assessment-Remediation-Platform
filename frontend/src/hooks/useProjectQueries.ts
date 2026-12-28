import { useQueries, useQuery } from '@tanstack/react-query'

import { NotFoundError } from '@/lib/errors'
import { queryKeys } from '@/lib/query-keys'
import { findingsService } from '@/services/findings.service'
import { projectsService } from '@/services/projects.service'
import { scansService } from '@/services/scans.service'
import type { AssessmentConfig, AuthorizedScope } from '@/types/domain'

interface UseProjectQueriesOptions {
  includeAssessmentConfigs?: boolean
  includeScopes?: boolean
}

// Membership can change independently of the current session. Recheck on
// navigation, search open and tab return, and periodically while visible.
export function useAuthorizedProjects(enabled = true) {
  return useQuery({
    queryKey: queryKeys.projects.list(),
    queryFn: ({ signal }) => projectsService.list(signal),
    enabled,
    staleTime: 0,
    refetchOnWindowFocus: true,
    refetchInterval: 15_000,
  })
}

export function useProjectQueries({
  includeAssessmentConfigs = false,
  includeScopes = true,
}: UseProjectQueriesOptions = {}) {
  const projectsQuery = useAuthorizedProjects()

  const scansQuery = useQuery({
    queryKey: queryKeys.scans.list(),
    queryFn: () => scansService.list(),
  })

  const findingsQuery = useQuery({
    queryKey: queryKeys.findings.list(),
    queryFn: () => findingsService.list(),
  })

  const projects =
    projectsQuery.isFetchedAfterMount && projectsQuery.isSuccess ? projectsQuery.data : []

  const allowed = new Set(projects.map((project) => project.id))
  const scopeQueries = useQueries({
    queries: (includeScopes ? projects : []).map((project) => ({
      queryKey: queryKeys.projects.scope(project.id),
      queryFn: async () => {
        try {
          return await projectsService.getScope(project.id)
        } catch (err) {
          if (err instanceof NotFoundError) return null
          throw err
        }
      },
      enabled: projects.length > 0,
    })),
  })

  const configQueries = useQueries({
    queries: includeAssessmentConfigs
      ? projects.map((project) => ({
          queryKey: queryKeys.projects.assessmentConfig(project.id),
          queryFn: () => projectsService.getAssessmentConfig(project.id),
          enabled: projects.length > 0,
        }))
      : [],
  })

  const scopeByProjectId = new Map<string, AuthorizedScope>()
  const configByProjectId = new Map<string, AssessmentConfig>()
  projects.forEach((project, idx) => {
    const scope = scopeQueries[idx]?.data
    if (scope) {
      scopeByProjectId.set(project.id, scope)
    }
    if (includeAssessmentConfigs) {
      const cfg = configQueries[idx]?.data
      if (cfg) {
        configByProjectId.set(project.id, cfg)
      }
    }
  })

  const isLoading =
    (!projectsQuery.isFetchedAfterMount && projectsQuery.isFetching) ||
    scansQuery.isLoading ||
    findingsQuery.isLoading
  const error = projectsQuery.error ?? scansQuery.error ?? null

  const refetchAll = () => {
    void projectsQuery.refetch()
    void scansQuery.refetch()
    void findingsQuery.refetch()
    scopeQueries.forEach((q) => void q.refetch())
    if (includeAssessmentConfigs) {
      configQueries.forEach((q) => void q.refetch())
    }
  }

  return {
    projects,
    scans: (scansQuery.data ?? []).filter((scan) => allowed.has(scan.projectId)),
    findings: findingsQuery.isSuccess
      ? findingsQuery.data.filter((finding) => allowed.has(finding.projectId))
      : null,
    scopeByProjectId,
    configByProjectId,
    isLoading,
    error,
    refetchAll,
  }
}
