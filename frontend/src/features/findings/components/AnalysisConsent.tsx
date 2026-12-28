import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { queryKeys } from '@/lib/query-keys'
import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { aiService } from '@/services/ai.service'

export function AnalysisConsent({
  actor,
  head,
  project,
  finding,
  revision,
}: {
  actor: string
  head: boolean
  project: string
  finding: string
  revision: number
}) {
  const [preview, setPreview] = useState<Awaited<ReturnType<typeof aiService.preview>>>()
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const client = useQueryClient()
  const config = useQuery({
    queryKey: queryKeys.ai.config(actor),
    queryFn: () => aiService.getConfig(),
    enabled: head,
    retry: false,
    staleTime: 0,
  })
  const queryKey = ['ai-recommendation', actor, project, finding, revision, head]
  const current = useQuery({
    queryKey,
    queryFn: () => aiService.current(project, finding),
    enabled: revision > 0,
    retry: false,
    gcTime: 0,
    staleTime: 0,
    refetchOnWindowFocus: true,
    // Check the local API while shared advice is displayed. Never trigger generation.
    refetchInterval: (query) =>
      !head && query.state.status === 'success' && query.state.data?.state === 'approved'
        ? 5000
        : false,
  })
  const advice =
    current.data?.revision === revision &&
    !current.isError &&
    (head || current.data.state === 'approved')
      ? current.data
      : null
  const ready =
    !!revision &&
    !current.isError &&
    !config.isError &&
    config.data?.state === 'enabled' &&
    config.data.modelConfigured
  async function review(decision: 'approve' | 'reject') {
    if (!advice) return
    setBusy(true)
    setMessage('')
    try {
      const result = await aiService.review(project, finding, advice.id, decision)
      client.setQueriesData({ queryKey, exact: true }, result)
    } catch {
      setMessage('Unable to save review. Refresh the finding and retry.')
    } finally {
      setBusy(false)
    }
  }
  async function load() {
    setBusy(true)
    setMessage('')
    try {
      setPreview(await aiService.preview(project, finding, revision))
    } catch {
      setMessage(
        'Preview unavailable. Check provider settings, current review and evidence availability.',
      )
    } finally {
      setBusy(false)
    }
  }
  async function decide(consent: boolean) {
    if (!preview || busy) return
    setBusy(true)
    setPreview(undefined)
    try {
      const result = await aiService.decide(project, finding, preview.ticket, consent)
      if (consent) {
        if (result.revision !== revision) setMessage('Finding changed. Refresh before reviewing.')
        else client.setQueriesData({ queryKey, exact: true }, result)
      }
    } catch {
      if (consent) void current.refetch()
      if (consent)
        setMessage(
          'Analysis unavailable. Settings or evidence may have changed. Preview again before retrying.',
        )
    } finally {
      if (!consent) setMessage('Declined. Nothing sent to the provider.')
      setBusy(false)
    }
  }
  return (
    <>
      <h2>Optional AI guidance</h2>
      {head ? (
        <>
          {!ready && (
            <p role="status">
              {!revision
                ? 'A current source review is required.'
                : current.isError
                  ? 'Guidance unavailable for this source.'
                  : config.isError
                    ? 'AI settings disconnected.'
                    : config.isLoading
                      ? 'Checking AI settings…'
                      : 'AI disabled or unconfigured.'}{' '}
              <Link to="/ai-settings" className="underline">
                AI settings
              </Link>
            </p>
          )}
          <p>E1 refers to the reviewed observation above. Previewing stays on this device.</p>
          {preview && ready ? (
            <div className="space-y-3">
              <p>
                {preview.provider} · {preview.model} · {preview.template}
              </p>
              <p>
                {preview.provider === 'ollama'
                  ? 'Local Ollama service'
                  : 'This sends data off-device and may use quota.'}{' '}
                Permission expires in two minutes.
              </p>
              <h3>Instructions</h3>
              <p>{preview.instructions}</p>
              <h3>Exact data to send</h3>
              <pre className="whitespace-pre-wrap break-all">{preview.content}</pre>
              <div className="flex flex-wrap gap-3">
                <Button variant="outline" disabled={busy} onClick={() => void decide(false)}>
                  Do not send
                </Button>
                <Button disabled={busy} onClick={() => void decide(true)}>
                  Allow one send to {preview.provider}
                </Button>
              </div>
            </div>
          ) : (
            <Button disabled={busy || !ready} onClick={() => void load()}>
              Preview AI input
            </Button>
          )}
        </>
      ) : (
        <p>Read-only · Only guidance approved for this project is shown.</p>
      )}
      <p role="status">{busy ? 'Working…' : message}</p>
      {current.isError && <p>Saved guidance unavailable. Check the latest source review.</p>}
      {advice && (
        <section aria-label="Advisory recommendation" className="space-y-2">
          <h3>AI suggestion · {advice.state}</h3>
          <p>
            {advice.provider} · {advice.model} · {advice.prompt_version} · revision{' '}
            {advice.revision}
          </p>
          <p>
            Generated{' '}
            <time dateTime={advice.created_at}>{new Date(advice.created_at).toLocaleString()}</time>
          </p>
          <p>
            Human review ·{' '}
            {advice.state === 'pending'
              ? 'Awaiting review'
              : advice.state === 'approved'
                ? 'Approved for project'
                : 'Rejected'}{' '}
            {advice.rejected_at || advice.approved_at
              ? new Date((advice.rejected_at ?? advice.approved_at)!).toLocaleString()
              : null}
          </p>
          <p>
            <a className="underline" href="#source-evidence">
              Evidence {advice.guidance.evidence_ids.join(', ')}
            </a>{' '}
            ·{' '}
            <a className="underline" href="#source-history">
              Source history
            </a>{' '}
            · Uncertainty {advice.guidance.uncertainty}
          </p>
          <p>{advice.guidance.summary}</p>
          <h4>Proposed remediation</h4>
          <ul>
            {advice.guidance.remediation.map((item) => (
              <li key={item.action}>
                {item.priority} · {item.action}
              </li>
            ))}
          </ul>
          <h4>Developer verification</h4>
          <ol className="list-decimal pl-5">
            {advice.guidance.verification_steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
          <p>Advisory only. Verify independently. Finding status and severity remain unchanged.</p>
          {head && advice.state === 'pending' && (
            <Button disabled={busy} onClick={() => void review('approve')}>
              Approve for project
            </Button>
          )}
          {head && advice.state !== 'rejected' && (
            <Button variant="outline" disabled={busy} onClick={() => void review('reject')}>
              {advice.state === 'approved' ? 'Withdraw approval' : 'Reject suggestion'}
            </Button>
          )}
        </section>
      )}
    </>
  )
}
