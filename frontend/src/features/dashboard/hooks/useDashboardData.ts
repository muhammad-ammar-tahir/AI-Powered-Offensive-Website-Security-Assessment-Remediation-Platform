import { useQueries, useQuery } from '@tanstack/react-query'

import { queryKeys } from '@/lib/query-keys'
import { findingsService } from '@/services/findings.service'
import { projectsService } from '@/services/projects.service'
import { scansService } from '@/services/scans.service'
import type { AuthorizedScope } from '@/types/domain'

export function useDashboardData() {
  const projectsQuery = useQuery({
    queryKey: queryKeys.projects.list(),
    queryFn: () => projectsService.list(),
  })

  const scansQuery = useQuery({
    queryKey: queryKeys.scans.list(),
    queryFn: () => scansService.list(),
  })

  const findingsQuery = useQuery({
    queryKey: queryKeys.findings.list(),
    queryFn: () => findingsService.list(),
  })

  const projects = projectsQuery.data ?? []

  const scopeQueries = useQueries({
    queries: projects.map((project) => ({
      queryKey: queryKeys.projects.scope(project.id),
      queryFn: () => projectsService.getScope(project.id),
      enabled: projects.length > 0,
    })),
  })

  const scopeByProjectId = new Map<string, AuthorizedScope>()
  projects.forEach((project, idx) => {
    const scope = scopeQueries[idx]?.data
    if (scope) {
      scopeByProjectId.set(project.id, scope)
    }
  })

  const isLoading = projectsQuery.isLoading || scansQuery.isLoading || findingsQuery.isLoading
  const error = projectsQuery.error ?? scansQuery.error ?? findingsQuery.error ?? null

  const refetchAll = () => {
    void projectsQuery.refetch()
    void scansQuery.refetch()
    void findingsQuery.refetch()
    scopeQueries.forEach((q) => void q.refetch())
  }

  return {
    projects,
    scans: scansQuery.data ?? [],
    findings: findingsQuery.data ?? [],
    scopeByProjectId,
    isLoading,
    error,
    refetchAll,
  }
}
