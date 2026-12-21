import { useProjectQueries } from '@/hooks/useProjectQueries'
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
  severityCounts: Record<FindingSeverity, number> | null
}

export function useProjectsData() {
  const {
    projects,
    scans,
    findings,
    scopeByProjectId,
    configByProjectId,
    isLoading,
    error,
    refetchAll,
  } = useProjectQueries({ includeAssessmentConfigs: true })

  const rows: ProjectRow[] = projects.map((project) => {
    const scope = scopeByProjectId.get(project.id)
    const assessmentConfig = configByProjectId.get(project.id) ?? null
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
    for (const f of findings ?? []) {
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
      severityCounts: findings ? severityCounts : null,
    }
  })

  return {
    rows,
    hasFindingsData: findings !== null,
    isLoading,
    error,
    refetchAll,
  }
}
