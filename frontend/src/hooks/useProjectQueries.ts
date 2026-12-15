import { useQueries, useQuery } from '@tanstack/react-query'

import { NotFoundError } from '@/lib/errors'
import { queryKeys } from '@/lib/query-keys'
import { findingsService } from '@/services/findings.service'
import { projectsService } from '@/services/projects.service'
import { scansService } from '@/services/scans.service'
import type { AssessmentConfig, AuthorizedScope } from '@/types/domain'

interface UseProjectQueriesOptions {
  includeAssessmentConfigs?: boolean
}

export function useProjectQueries({
  includeAssessmentConfigs = false,
}: UseProjectQueriesOptions = {}) {
  const projectsQuery = useQuery({
    queryKey: queryKeys.projects.list(),
    queryFn: () => projectsService.list(),
  })

  const scansQuery = useQuery({
    queryKey: queryKeys.scans.list(),
    queryFn: async () => {
      try {
        return await scansService.list()
      } catch (err) {
        if (err instanceof NotFoundError) return []
        throw err
      }
    },
  })

  const findingsQuery = useQuery({
    queryKey: queryKeys.findings.list(),
    queryFn: async () => {
      try {
        return await findingsService.list()
      } catch (err) {
        if (err instanceof NotFoundError) return []
        throw err
      }
    },
  })

  const projects = projectsQuery.data ?? []

  const scopeQueries = useQueries({
    queries: projects.map((project) => ({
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
          queryFn: async () => {
            try {
              return await projectsService.getAssessmentConfig(project.id)
            } catch (err) {
              if (err instanceof NotFoundError) return null
              throw err
            }
          },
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

  const isLoading = projectsQuery.isLoading || scansQuery.isLoading || findingsQuery.isLoading
  const error = projectsQuery.error ?? scansQuery.error ?? findingsQuery.error ?? null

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
    scans: scansQuery.data ?? [],
    findings: findingsQuery.data ?? [],
    scopeByProjectId,
    configByProjectId,
    isLoading,
    error,
    refetchAll,
  }
}

