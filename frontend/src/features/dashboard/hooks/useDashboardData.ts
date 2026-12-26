import { useProjectQueries } from '@/hooks/useProjectQueries'

export function useDashboardData() {
  const { projects, scans, findings, isLoading, error, refetchAll } = useProjectQueries({
    includeScopes: false,
  })

  return {
    projects,
    scans,
    findings,
    isLoading,
    error,
    refetchAll,
  }
}
