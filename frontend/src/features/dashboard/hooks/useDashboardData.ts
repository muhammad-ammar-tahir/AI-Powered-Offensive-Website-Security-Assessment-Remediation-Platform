import { useProjectQueries } from '@/hooks/useProjectQueries'

export function useDashboardData() {
  const { projects, scans, findings, scopeByProjectId, isLoading, error, refetchAll } =
    useProjectQueries()

  return {
    projects,
    scans,
    findings,
    scopeByProjectId,
    isLoading,
    error,
    refetchAll,
  }
}
