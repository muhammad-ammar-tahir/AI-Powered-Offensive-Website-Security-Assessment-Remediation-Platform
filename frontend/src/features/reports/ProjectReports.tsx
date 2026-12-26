import { Download, FileText } from 'lucide-react'
import { ProjectPicker } from '@/components/shared/ProjectPicker'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { PageHeader } from '@/components/shared/PageHeader'
import { projectsService } from '@/services/projects.service'
import { reportsService as service, type ExportRow } from '@/services/reports.service'
import { findingsService } from '@/services/findings.service'
import { queryKeys } from '@/lib/query-keys'
import type { ReportType } from '@/types/domain'

const control = 'rounded border border-slate-700 bg-slate-900 p-2'
const link = 'text-cyan-300 underline underline-offset-4'

export function ProjectReports() {
  const [params, set] = useSearchParams()
  const projects = useQuery({
    queryKey: queryKeys.projects.list(),
    queryFn: () => projectsService.list(),
  })
  const project = projects.data?.find((p) => p.id === params.get('projectId'))
  return (
    <div className="space-y-5 text-slate-200">
      <PageHeader title="Reports" subtitle="Private exports from saved project evidence." />
      {projects.isError ? (
        <Button onClick={() => void projects.refetch()}>Retry loading projects</Button>
      ) : !projects.data ? (
        <p>Loading projects…</p>
      ) : !projects.data.length ? (
        <p>No authorized projects</p>
      ) : (
        <>
          <ProjectPicker
            projects={projects.data}
            project={project}
            label="Report project"
            onSelect={(projectId) => set({ projectId })}
          />
          {project ? (
            <Workspace key={project.id} project={project.id} />
          ) : params.get('projectId') ? (
            <p>Project unavailable.</p>
          ) : null}
        </>
      )}
    </div>
  )
}

function Workspace({ project }: { project: string }) {
  const [type, setType] = useState<ReportType>('executive')
  const [offset, setOffset] = useState(0)
  const [busy, setBusy] = useState(false)
  const [retry, setRetry] = useState<{ key: string; type: ReportType }>()
  const [notice, setNotice] = useState('')
  const reports = useQuery({
    queryKey: ['private-reports', project, offset],
    queryFn: () => service.projectReports(project, offset),
    gcTime: 0,
    retry: false,
    refetchInterval: (q) =>
      q.state.data?.some((r) => r.status === 'queued' || r.status === 'generating') ? 2000 : false,
  })
  const tasks = useQuery({
    queryKey: ['report-tasks', project],
    queryFn: () => findingsService.listRemediationTasks(project),
    gcTime: 0,
    retry: false,
  })
  async function generate(kind: ReportType, key: string = crypto.randomUUID()) {
    setBusy(true)
    setNotice('')
    try {
      const row = await service.request(project, kind, key)
      setRetry(undefined)
      setNotice('Report request accepted · ' + row.id)
      if (offset === 0) await reports.refetch()
      else setOffset(0)
    } catch {
      setRetry({ type: kind, key })
      setNotice('Request not confirmed. Retry the same request.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <nav aria-label="Evidence tools" className="flex flex-wrap gap-4">
        <Link className={link} to={'/findings?projectId=' + project}>
          Imported findings
        </Link>
        <Link className={link} to={'/retest/' + project}>
          Compare batches
        </Link>
      </nav>
      <Card className="space-y-3 p-5">
        <h2 className="font-semibold">Generate private report</h2>
        <p className="text-amber-300">
          Synthetic imports · Coverage unavailable. Missing checks do not establish safety.
        </p>
        <p>
          All saved imports at request time. Exports expire after 24 hours. Keep downloaded files
          private.
        </p>
        <div className="flex flex-wrap gap-3">
          <label>
            Report type{' '}
            <select
              className={control}
              value={type}
              onChange={(e) => setType(e.target.value as ReportType)}
            >
              <option value="executive">Executive</option>
              <option value="technical">Technical</option>
            </select>
          </label>
          <Button disabled={busy || !!retry} onClick={() => void generate(type)}>
            Generate report
          </Button>
          {retry && (
            <Button disabled={busy} onClick={() => void generate(retry.type, retry.key)}>
              Retry request
            </Button>
          )}
        </div>
        <p role="status">{busy ? 'Requesting report…' : notice}</p>
      </Card>
      <section aria-label="Private reports" className="space-y-3">
        {reports.isError ? (
          <Button onClick={() => void reports.refetch()}>Reports unavailable. Retry</Button>
        ) : !reports.data ? (
          <p>Loading reports…</p>
        ) : (
          <>
            {!reports.data.length && <p>No unexpired reports on this page.</p>}
            {reports.data.map((row) => (
              <ReportRow
                key={row.id}
                row={row}
                retry={() => void generate(row.type, row.request_key)}
                busy={busy}
              />
            ))}
            {offset > 0 && <Button onClick={() => setOffset(offset - 20)}>Previous reports</Button>}
            {reports.data.length === 20 && (
              <Button onClick={() => setOffset(offset + 20)}>Next reports</Button>
            )}
          </>
        )}
      </section>
      <Card className="space-y-2 p-5">
        <h2>Remediation tasks</h2>
        {tasks.isError ? (
          <Button onClick={() => void tasks.refetch()}>Retry loading tasks</Button>
        ) : !tasks.data ? (
          <p>Loading tasks…</p>
        ) : !tasks.data.length ? (
          <p>No assignments.</p>
        ) : (
          tasks.data.map(
            (t) =>
              'revision' in t && (
                <Link
                  className={link + ' block break-words'}
                  key={t.id}
                  to={'/findings/' + t.findingId + '?projectId=' + project}
                >
                  {t.status.replaceAll('_', ' ')} · {t.progress}% · {t.overdue ? 'Overdue' : 'Due'}{' '}
                  {t.dueDate} · {t.assignee ? 'View assignment' : 'Reassignment required'}{' '}
                  {t.findingId}
                </Link>
              ),
          )
        )}
      </Card>
    </>
  )
}

function ReportRow({ row, retry, busy }: { row: ExportRow; retry: () => void; busy: boolean }) {
  const pending = row.status === 'queued' || row.status === 'generating'
  const delayed = pending && new Date().getTime() - Date.parse(row.updated_at) >= 180000
  return (
    <Card className="space-y-2 break-words p-5">
      <h3 className="flex flex-wrap items-center gap-2 font-mono text-sm">
        <FileText aria-hidden="true" className="size-5 text-primary" />
        {row.type} · {row.id}
      </h3>
      <p>
        Created {new Date(row.created_at).toLocaleString()} · Expires{' '}
        {new Date(row.expires_at).toLocaleString()}
      </p>
      <p
        role="status"
        className="w-fit rounded-full border bg-background px-3 py-1 font-mono text-xs"
      >
        {row.status} · {row.progress}%
      </p>
      {pending && (
        <progress aria-label={'Generation progress for ' + row.id} max={100} value={row.progress} />
      )}
      {(delayed || row.status === 'failed') && (
        <Button disabled={busy} onClick={retry}>
          Retry report
        </Button>
      )}
      {row.status === 'ready' && (
        <div className="flex flex-wrap gap-4">
          {row.formats.map((format) => (
            <a
              key={format}
              className="inline-flex items-center gap-2 rounded-lg border border-primary/30 bg-primary/5 px-3 py-2 text-sm font-medium text-primary hover:bg-primary/15"
              download={row.id + '.' + format}
              href={service.downloadUrl(row.project_id, row.id, format)}
              aria-label={'Download ' + format.toUpperCase() + ' for ' + row.id}
            >
              <Download className="size-4" aria-hidden="true" /> Download {format.toUpperCase()}
            </a>
          ))}
        </div>
      )}
    </Card>
  )
}
