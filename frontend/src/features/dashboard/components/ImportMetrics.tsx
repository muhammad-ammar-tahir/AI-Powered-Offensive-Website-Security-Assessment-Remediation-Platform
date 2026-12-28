import { ProjectPicker } from '@/components/shared/ProjectPicker'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Card } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import type { Project } from '@/types/domain'

export function ImportMetrics({ projects }: { projects: Project[] }) {
  const [choice, set] = useState('')
  const project = projects.find((p) => p.id === choice)
  const summary = useQuery({
    queryKey: ['import-metrics', choice],
    queryFn: async () => {
      const { reportsService } = await import('@/services/reports.service')
      return reportsService.summary(choice)
    },
    enabled: !!project,
    retry: false,
    gcTime: 0,
  })
  const totals = summary.data
  return (
    <Card className="gap-3 bg-background p-4" aria-label="Import metrics">
      <h2 className="text-sm font-medium text-slate-300">
        Synthetic evidence · Excluded from risk metrics
      </h2>
      <ProjectPicker
        projects={projects}
        project={project}
        label="Evidence project"
        onSelect={set}
      />
      {project && (
        <>
          {summary.isError ? (
            <Button onClick={() => void summary.refetch()}>Metrics unavailable. Retry</Button>
          ) : totals ? (
            <p role="status" className="font-mono text-sm text-slate-200">
              {totals.imports} batches · {totals.ready} ready reports · {totals.review} awaiting
              review · {totals.overdue} overdue tasks · Coverage unavailable
            </p>
          ) : (
            <p>Loading totals…</p>
          )}
          <Link className="text-cyan-300 underline" to={'/reports?projectId=' + project.id}>
            Reports and remediation
          </Link>
        </>
      )}
    </Card>
  )
}
