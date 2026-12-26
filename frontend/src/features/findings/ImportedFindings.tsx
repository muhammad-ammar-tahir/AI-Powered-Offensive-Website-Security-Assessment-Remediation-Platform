import { PageHeader } from '@/components/shared/PageHeader'
import { queryKeys } from '@/lib/query-keys'
import { ProjectPicker } from '@/components/shared/ProjectPicker'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { findingsService as service, type ReportType } from '@/services/findings.service'
import { projectsService } from '@/services/projects.service'
import { useAuth } from '@/features/auth'
import { RemediationPanel } from './components/RemediationPanel'
import { AnalysisConsent } from './components/AnalysisConsent'
import { EvidencePreview } from './components/EvidencePreview'

const formats: Record<string, ReportType> = {
  JSON: 'application/json',
  'Nmap XML': 'application/xml',
  'Nuclei JSONL': 'application/jsonl',
  'httpx JSONL': 'application/x-ndjson',
  'Lynis text': 'text/plain',
}
const control = 'rounded-md border border-slate-700 bg-slate-900 p-2 text-sm'
const panel = 'gap-3 p-5 break-words'
const link = 'text-cyan-300 underline underline-offset-4'
function Retry({ retry }: { retry: () => void }) {
  return (
    <p role="alert">
      Data unavailable. Check project access or connection.{' '}
      <Button variant="outline" onClick={retry}>
        Retry
      </Button>
    </p>
  )
}

export function ImportedFindings() {
  const { findingId } = useParams()
  const [params, setParams] = useSearchParams()
  const projects = useQuery({
    queryKey: queryKeys.projects.list(),
    queryFn: () => projectsService.list(),
  })
  if (projects.isError) return <Retry retry={() => void projects.refetch()} />
  if (!projects.data) return <p role="status">Loading projects…</p>
  const project = projects.data.find((p) => p.id === params.get('projectId'))
  return (
    <div className="space-y-5 text-slate-200">
      <PageHeader
        title="Imported findings"
        subtitle="Inspect source records, review evidence and track remediation."
      />
      <p className="rounded-lg border border-amber-400/20 bg-amber-400/5 px-4 py-3 text-sm text-amber-200">
        Synthetic records only · Coverage unavailable · Excluded from dashboard metrics
      </p>
      <ProjectPicker
        projects={projects.data}
        project={project}
        placeholder="Select a project"
        disabled={!!findingId}
        onSelect={(projectId) => setParams({ projectId })}
      />
      {project && (
        <nav className="flex flex-wrap gap-4" aria-label="Project evidence">
          <Link className={link} to={'/retest/' + project.id}>
            Compare batches
          </Link>
          <Link className={link} to={'/reports?projectId=' + project.id}>
            Project reports
          </Link>
        </nav>
      )}
      {!project ? (
        <p>
          {!projects.data.length
            ? 'No accessible projects.'
            : params.has('projectId') || findingId
              ? 'Project unavailable.'
              : 'Choose a project to review imports.'}{' '}
          {findingId && (
            <Link className={link} to="/findings">
              Choose project
            </Link>
          )}
        </p>
      ) : findingId ? (
        <Detail
          key={project.id + findingId}
          project={project.id}
          id={findingId}
          owner={project.owner}
        />
      ) : (
        <Records key={project.id} project={project.id} />
      )}
    </div>
  )
}

function ImportForm({ project, onSave }: { project: string; onSave: () => void }) {
  const [file, setFile] = useState<File>()
  const [format, setFormat] = useState<ReportType>('application/json')
  const [preview, setPreview] = useState<
    Awaited<ReturnType<typeof service.previewReport>> & { bytes: ArrayBuffer }
  >()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  function clear() {
    setPreview(undefined)
    setError('')
    setMessage('')
  }
  async function submit() {
    if (!file || busy) return
    setError('')
    setMessage('')
    if (!file.size || file.size > 65536) {
      setError('Choose a file of 1 to 65,536 bytes.')
      return
    }
    setBusy(true)
    try {
      if (!preview) {
        const bytes = await file.arrayBuffer()
        setPreview({ ...(await service.previewReport(project, bytes, format)), bytes })
      } else {
        const batch = await service.importReport(project, preview.bytes, format)
        setPreview(undefined)
        setMessage(
          'Saved ' +
            batch.source +
            ' · ' +
            batch.status +
            ' · ' +
            batch.observations.length +
            ' records',
        )
        onSave()
      }
    } catch {
      setError(
        preview
          ? 'Import failed. Check access and retry.'
          : 'Preview failed. Check format, access and connection, then retry.',
      )
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card className={panel}>
      <h2 className="font-semibold">Import a local report</h2>
      <div className="flex flex-wrap items-end gap-3">
        <label>
          Report format{' '}
          <select
            disabled={busy}
            className={control}
            value={format}
            onChange={(e) => {
              clear()
              setFormat(e.target.value as ReportType)
            }}
          >
            {Object.entries(formats).map(([name, value]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Local report (up to 64 KiB)
          <Input
            type="file"
            disabled={busy}
            onChange={(e) => {
              clear()
              setFile(e.target.files?.[0])
            }}
          />
        </label>
        <Button disabled={!file || busy} onClick={() => void submit()}>
          {busy
            ? 'Working…'
            : (error ? 'Retry ' : '') + (preview ? 'Import report' : 'Preview report')}
        </Button>
      </div>
      {preview && (
        <div role="status">
          Preview · {preview.source} · {preview.status} · {preview.count} records
          <p>{preview.warnings.length} warnings</p>
          {preview.warnings.map((w, i) => (
            <p key={i}>{w}</p>
          ))}
        </div>
      )}
      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
    </Card>
  )
}

function Records({ project }: { project: string }) {
  const [params, set] = useSearchParams()
  const data = useQuery({
    queryKey: ['imported-findings', project],
    queryFn: () => service.importedProject(project),
  })
  const rows = data.data?.findings ?? []
  const groups = new Map(
    data.data?.groups.flatMap((g) => g.members.map((m) => [m.findingId, { g, m }] as const)),
  )
  const options = {
    Severity: ['critical', 'high', 'medium', 'low', 'info'],
    Status: ['open', 'fixed', 'accepted_risk', 'regressed'],
    Confidence: ['potential', 'confirmed', 'informational'],
    Source: [...new Set(rows.map((r) => r.scanner))].sort(),
  }
  function change(key: string, value: string) {
    const next = new URLSearchParams(params)
    next.delete('page')
    if (value) next.set(key, value)
    else next.delete(key)
    set(next, { replace: true })
  }
  const matches = rows.filter((r) => {
    const values = {
      Severity: r.severity,
      Status: r.reviewStatus,
      Confidence: r.confidence,
      Source: r.scanner,
    }
    return (
      Object.entries(values).every(([k, v]) => !params.get(k) || params.get(k) === v) &&
      [r.id, r.component, r.title, groups.get(r.id)?.m.rule]
        .join(' ')
        .toLowerCase()
        .includes((params.get('q') ?? '').toLowerCase())
    )
  })
  const size = 10
  const pages = Math.max(1, Math.ceil(matches.length / size))
  const page = Math.min(pages, Math.max(1, parseInt(params.get('page') ?? '1', 10) || 1))
  return (
    <>
      <ImportForm
        project={project}
        onSave={() => {
          set({ projectId: project })
          void data.refetch()
        }}
      />
      {data.isError ? (
        <Retry retry={() => void data.refetch()} />
      ) : !data.data ? (
        <p role="status">Loading findings…</p>
      ) : (
        <>
          <div className="flex flex-wrap items-end gap-3">
            <label>
              Search findings
              <Input value={params.get('q') ?? ''} onChange={(e) => change('q', e.target.value)} />
            </label>
            {Object.entries(options).map(([k, items]) => (
              <label key={k}>
                {k}{' '}
                <select
                  className={control}
                  aria-label={k}
                  value={params.get(k) ?? ''}
                  onChange={(e) => change(k, e.target.value)}
                >
                  <option value="">All</option>
                  {items.map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
              </label>
            ))}
            <Button variant="outline" onClick={() => set({ projectId: project })}>
              Clear filters
            </Button>
          </div>
          <p role="status">
            {matches.length} of {rows.length} findings
          </p>
          {matches.slice((page - 1) * size, page * size).map((row) => {
            const group = groups.get(row.id)
            return (
              <Card key={row.id} className="gap-2 break-words p-5 hover:ring-primary/40">
                <Link className={link} to={'/findings/' + row.id + '?' + params}>
                  {group?.m.rule ?? row.title} · {row.id}
                </Link>
                <p>
                  {row.scanner} · {row.component} · {row.severity} · {row.confidence} ·{' '}
                  {row.reviewStatus}
                </p>
                {group ? (
                  <details>
                    <summary className="cursor-pointer text-sm font-medium text-primary">
                      Review group · {group.g.members.length} source records
                    </summary>
                    <p>{group.g.mergeReason}</p>
                    {group.g.reviewReasons.map((reason) => (
                      <p key={reason}>{reason}</p>
                    ))}
                    {group.g.members.map((m) => (
                      <p key={m.findingId}>
                        <Link className={link} to={'/findings/' + m.findingId + '?' + params}>
                          {m.source} · {m.rule} · {m.batchId} · row {m.ordinal + 1}
                        </Link>{' '}
                        · {m.sourceSeverity ?? 'Unknown severity'} · {m.confidence}
                      </p>
                    ))}
                  </details>
                ) : (
                  <p>Group unavailable</p>
                )}
              </Card>
            )
          })}
          <div className="flex items-center gap-3">
            <Button disabled={page === 1} onClick={() => change('page', String(page - 1))}>
              Previous
            </Button>
            Page {page} of {pages}
            <Button disabled={page === pages} onClick={() => change('page', String(page + 1))}>
              Next
            </Button>
          </div>
        </>
      )}
    </>
  )
}

function Detail({ project, id, owner }: { project: string; id: string; owner: string }) {
  const [params] = useSearchParams()
  const { currentUser } = useAuth()
  const [after, setAfter] = useState(0)
  const detail = useQuery({
    queryKey: ['imported-detail', project, id],
    gcTime: 0,
    queryFn: () => service.getImported(project, id),
  })
  const history = useQuery({
    queryKey: ['imported-history', project, id, after],
    queryFn: () => service.importedHistory(project, id, after, 51),
  })
  const row = detail.data
  const ref = row?.observation.evidenceRef
  const evidence = useQuery({
    queryKey: ['imported-evidence', project, id, ref],
    enabled: !!ref && row?.observation.retentionStatus === 'available',
    gcTime: 0,
    retry: false,
    queryFn: () => service.getImportedEvidence(project, ref!),
  })
  return (
    <>
      <Link className={link} to={'/findings?' + params}>
        Back to findings
      </Link>
      {detail.isError ? (
        <Retry retry={() => void detail.refetch()} />
      ) : !row ? (
        <p>Loading finding…</p>
      ) : (
        <>
          <Card className={panel}>
            <h2>{row.title}</h2>
            <p>
              {row.reviewStatus} · {row.severity} · {row.confidence}
            </p>
            <p>
              Batch {row.batch.id} · {row.batch.status} · {row.batch.parserVersion}
            </p>
            {row.batch.warnings.map((w, i) => (
              <p key={i}>{w}</p>
            ))}
            <h3 id="source-evidence" tabIndex={-1}>
              Redacted evidence
            </h3>
            {row.observation.retentionStatus !== 'available' ? (
              <p>Evidence {row.observation.retentionStatus}</p>
            ) : evidence.isError ? (
              <Retry retry={() => void evidence.refetch()} />
            ) : evidence.data ? (
              <pre className="whitespace-pre-wrap">
                <EvidencePreview content={JSON.stringify(evidence.data.evidence, null, 2)} />
              </pre>
            ) : (
              <p>Loading evidence…</p>
            )}
          </Card>
          {currentUser && (
            <Card className={panel}>
              <RemediationPanel
                project={project}
                finding={id}
                user={currentUser.id}
                manage={currentUser.role === 'head' || currentUser.id === owner}
              />
            </Card>
          )}
          {(row.observation.retentionStatus !== 'available' || evidence.isError) && (
            <p role="status">AI guidance unavailable. Source evidence is stale or inaccessible.</p>
          )}
          {currentUser && evidence.isSuccess && row.observation.retentionStatus === 'available' && (
            <Card className={panel}>
              <AnalysisConsent
                head={currentUser.role === 'head'}
                key={row.statusRevision}
                revision={row.statusRevision}
                project={project}
                finding={id}
              />
            </Card>
          )}
          <Card className={panel}>
            <h2 id="source-history" tabIndex={-1}>
              Review history
            </h2>
            {history.isError ? (
              <Retry retry={() => void history.refetch()} />
            ) : !history.data ? (
              <p>Loading history…</p>
            ) : (
              <>
                {!history.data.length && <p>No recorded transitions.</p>}
                {history.data.slice(0, 50).map((e) => (
                  <div key={e.revision}>
                    <p>
                      {e.fromStatus} → {e.toStatus} · {e.rationale}
                    </p>
                    <p>
                      {e.timestamp} · {e.actorId ?? 'System'} · {e.batchId} ·{' '}
                      {e.affectedVersion ?? 'Version unknown'}
                    </p>
                    {e.expiresAt && <p>Expires {e.expiresAt}</p>}
                  </div>
                ))}
                {after > 0 && <Button onClick={() => setAfter(after - 50)}>Earlier</Button>}
                {history.data.length > 50 && (
                  <Button onClick={() => setAfter(after + 50)}>Later</Button>
                )}
              </>
            )}
          </Card>
        </>
      )}
    </>
  )
}
