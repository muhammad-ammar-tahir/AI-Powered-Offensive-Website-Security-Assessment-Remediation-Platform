import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { useAuth } from '@/features/auth'
import { findingsService as service } from '@/services/findings.service'
import { projectsService } from '@/services/projects.service'
import { queryKeys } from '@/lib/query-keys'

const control = 'block max-w-full rounded border border-slate-700 bg-slate-900 p-2'

export function BatchComparison() {
  const { projectId, jobId } = useParams()
  const { currentUser } = useAuth()
  const projects = useQuery({
    queryKey: queryKeys.projects.list(),
    queryFn: () => projectsService.list(),
  })
  const [selected, setSelected] = useState<string>()
  const project = projects.data?.find((p) => p.id === (selected ?? projectId))
  return (
    <main className="space-y-4 text-slate-200">
      <h1 className="text-2xl font-semibold">Compare saved evidence</h1>
      <p>
        Synthetic imports only. Comparisons use import order and exact package versions. Assessment
        coverage is unavailable.
      </p>
      {jobId && <p>Job comparisons are unavailable. Choose two stored report batches.</p>}
      {projects.isError ? (
        <Button onClick={() => void projects.refetch()}>Retry loading projects</Button>
      ) : (
        <>
          <label>
            Project
            <select
              className={control}
              value={project?.id ?? ''}
              onChange={(e) => setSelected(e.target.value)}
            >
              <option value="">Choose project</option>
              {projects.data?.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
          {projects.data && !project && (selected ?? projectId) && <p>Project unavailable.</p>}
          {project && currentUser && (
            <Pair
              key={project.id}
              project={project.id}
              review={currentUser.role === 'head' || project.owner === currentUser.id}
            />
          )}
        </>
      )}
    </main>
  )
}

function Pair({ project, review }: { project: string; review: boolean }) {
  const [before, setBefore] = useState('')
  const [after, setAfter] = useState('')
  const batches = useQuery({
    queryKey: ['comparison-batches', project],
    queryFn: () => service.comparisonBatches(project),
    gcTime: 0,
  })
  const left = batches.data?.find((b) => b.id === before)
  const right = batches.data?.find((b) => b.id === after)
  const ordered = !!left && !!right && Date.parse(left.createdAt) < Date.parse(right.createdAt)
  const diff = useQuery({
    queryKey: ['comparison', project, before, after],
    queryFn: () => service.compareBatches(project, before, after),
    enabled: ordered,
    gcTime: 0,
    retry: false,
  })
  if (batches.isError)
    return <Button onClick={() => void batches.refetch()}>Retry loading imports</Button>
  if (!batches.data) return <p>Loading saved batches…</p>
  if (batches.data.length < 2) return <p>Two existing report batches are required.</p>
  const options = batches.data.map((b) => (
    <option key={b.id} value={b.id}>
      {b.createdAt} · {b.source} · {b.status} · {b.id.slice(0, 8)}
    </option>
  ))
  return (
    <>
      <Link className="block text-cyan-300 underline" to={'/reports?projectId=' + project}>
        Project reports
      </Link>
      <label>
        Baseline
        <select className={control} value={before} onChange={(e) => setBefore(e.target.value)}>
          <option value="">Choose baseline</option>
          {options}
        </select>
      </label>
      <label>
        Follow-up
        <select className={control} value={after} onChange={(e) => setAfter(e.target.value)}>
          <option value="">Choose follow-up</option>
          {options}
        </select>
      </label>
      {left &&
        right &&
        (!ordered ? (
          <p role="alert">Choose a later follow-up batch.</p>
        ) : diff.isError ? (
          <Button onClick={() => void diff.refetch()}>Comparison unavailable. Retry</Button>
        ) : !diff.data ? (
          <p>Comparing…</p>
        ) : (
          <>
            <p role="status">
              {Object.entries(diff.data.counts)
                .map(([label, n]) => label.replaceAll('_', ' ') + ' ' + n)
                .join(' · ')}
            </p>
            {!diff.data.records.length && (
              <p>No comparable issue records. This does not establish a clean result.</p>
            )}
            {diff.data.records.map((row) => (
              <Card
                key={[...row.baseline_findings, ...row.followup_findings].join()}
                className="space-y-2 p-4 break-words"
              >
                <h2 className="font-semibold capitalize">{row.outcome.replaceAll('_', ' ')}</h2>
                <p>{row.reason}</p>
                {(
                  [
                    ['Baseline', row.baseline_findings],
                    ['Follow-up', row.followup_findings],
                  ] as const
                ).map(([label, ids]) =>
                  ids.map((id) => (
                    <Link
                      className="block text-cyan-300 underline"
                      key={id}
                      to={'/findings/' + id + '?projectId=' + project}
                    >
                      {label} finding {id}
                    </Link>
                  )),
                )}
                {review &&
                  row.outcome === 'candidate_resolved' &&
                  row.baseline_findings.map((id) => (
                    <ConfirmFix key={id + after} project={project} finding={id} baseline={before} />
                  ))}
              </Card>
            ))}
          </>
        ))}
    </>
  )
}

function ConfirmFix({
  project,
  finding,
  baseline,
}: {
  project: string
  finding: string
  baseline: string
}) {
  const client = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(false)
  const detail = useQuery({
    queryKey: ['imported-detail', project, finding],
    queryFn: () => service.getImported(project, finding),
    gcTime: 0,
    retry: false,
  })
  const row = detail.data
  if (
    detail.isError ||
    !row ||
    row.batch.id !== baseline ||
    row.observation.retentionStatus !== 'available'
  )
    return <p>Review unavailable.</p>
  if (row.reviewStatus !== 'open' && row.reviewStatus !== 'regressed')
    return <p>Current status: {row.reviewStatus}</p>
  async function confirm(revision: number) {
    setBusy(true)
    setError(false)
    try {
      await service.reviewImported(project, finding, {
        expectedRevision: revision,
        status: 'fixed',
        batchId: baseline,
        reviewed: true,
        rationale: 'remediation_verified',
      })
      await Promise.all([
        detail.refetch(),
        client.invalidateQueries({ queryKey: ['imported-history', project, finding] }),
        client.invalidateQueries({ queryKey: ['imported-findings', project] }),
      ])
    } catch {
      setError(true)
    } finally {
      setBusy(false)
    }
  }
  return (
    <form
      key={row.statusRevision}
      onSubmit={(e) => {
        e.preventDefault()
        void confirm(row.statusRevision)
      }}
    >
      <label>
        <input type="checkbox" required /> I independently verified the fix for {finding}.
      </label>
      <Button disabled={busy}>Confirm reviewed fix</Button>
      {error && <p role="alert">Review could not be saved. Reload the finding and retry.</p>}
    </form>
  )
}
