import { useQueries, useQuery } from '@tanstack/react-query'

import { queryKeys } from '@/lib/query-keys'
import { findingsService } from '@/services/findings.service'
import { projectsService } from '@/services/projects.service'
import { scansService } from '@/services/scans.service'
import type {
  AssessmentConfig,
  AuthorizedScope,
  FindingSeverity,
  Project,
  ScanDepth,
} from '@/types/domain'

export interface ProjectRow {
  project: Project
  scopeApproved: boolean
  scope: AuthorizedScope | undefined
  assessmentConfig: AssessmentConfig | null
  lastScanDepth: ScanDepth | null
  severityCounts: Record<FindingSeverity, number>
}

export function useProjectsData() {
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

  const configQueries = useQueries({
    queries: projects.map((project) => ({
      queryKey: queryKeys.projects.assessmentConfig(project.id),
      queryFn: () => projectsService.getAssessmentConfig(project.id),
      enabled: projects.length > 0,
    })),
  })

  const scans = scansQuery.data ?? []
  const findings = findingsQuery.data ?? []

  const rows: ProjectRow[] = projects.map((project, idx) => {
    const scope = scopeQueries[idx]?.data
    const assessmentConfig = configQueries[idx]?.data ?? null
    const projectScans = scans
      .filter((s) => s.projectId === project.id)
      .sort((a, b) => new Date(b.startedAt).getTime() - new Date(a.startedAt).getTime())

    const severityCounts: Record<FindingSeverity, number> = {
      critical: 0,
      high: 0,
      medium: 0,
      low: 0,
      info: 0,
    }
    for (const f of findings) {
      if (f.projectId === project.id && (f.status === 'open' || f.status === 'in_remediation')) {
        severityCounts[f.severity] += 1
      }
    }

    return {
      project,
      scopeApproved: scope?.approved === true,
      scope,
      assessmentConfig,
      lastScanDepth: projectScans[0]?.depth ?? null,
      severityCounts,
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
    rows,
    isLoading,
    error,
    refetchAll,
  }
}
