import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Card } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { reportsService } from '@/services/reports.service'
import type { Project } from '@/types/domain'

export function ImportMetrics({ projects }: { projects: Project[] }) {
  const [choice, set] = useState('')
  const project = projects.find((p) => p.id === choice)
  const summary = useQuery({
    queryKey: ['import-metrics', choice],
    queryFn: () => reportsService.summary(choice),
    enabled: !!project,
    retry: false,
    gcTime: 0,
  })
  const totals = summary.data
  return (
    <Card className="space-y-3 p-5" aria-label="Import metrics">
      <h2>Synthetic evidence · Excluded from risk metrics</h2>
      <label>
        Evidence project{' '}
        <select
          className="rounded border border-slate-700 bg-slate-900 p-2"
          value={project?.id ?? ''}
          onChange={(e) => set(e.target.value)}
        >
          <option value="">Choose project</option>
          {projects.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      </label>
      {project && (
        <>
          {summary.isError ? (
            <Button onClick={() => void summary.refetch()}>Metrics unavailable. Retry</Button>
          ) : totals ? (
            <p role="status">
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
