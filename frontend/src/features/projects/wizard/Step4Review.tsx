import { useState } from 'react'
import { CheckCircle2, Edit2, Loader2, ShieldCheck, XCircle } from 'lucide-react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { SCANNER_MODULE_LABELS } from '@/features/projects/wizard/scanner-modules'
import { configSaveError, useWizard } from '@/features/projects/wizard/wizard-context'
import { queryKeys } from '@/lib/query-keys'
import { AssessmentConfigSchema } from '@/lib/zod-schemas'
import { isDemo } from '@/mocks/demo-data'
import { projectsService } from '@/services/projects.service'

export function Step4Review() {
  const navigate = useNavigate()
  const { state, setProjectId, saveConfig, discardDraft } = useWizard()
  const location = useLocation()
  const client = useQueryClient()
  const [failed, setFailed] = useState<ReturnType<typeof configSaveError> | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const validation = state.scopeValidation
  const allScopeChecksPassed = Boolean(
    validation?.dnsResolves &&
    validation.noOutOfScopeRedirects &&
    validation.privateRangeDeclared &&
    validation.noBlockedDestinations,
  )

  const requiresAck = state.config.profile === 'active' || state.config.depth === 'deep'
  const ackSatisfied = !requiresAck || state.impactAcknowledged
  const canApprove =
    allScopeChecksPassed && ackSatisfied && (isDemo || Boolean(validation?.revision))

  const handleApproveAndCreate = async () => {
    if (!canApprove || submitting) return
    const parsedConfig = AssessmentConfigSchema.safeParse(state.config)
    if (!parsedConfig.success) {
      toast.error('Assessment configuration is invalid — review Step 3')
      return
    }
    setSubmitting(true)
    let approved = Boolean(failed)
    try {
      let targetId = state.projectId
      if (!targetId) {
        const created = await projectsService.create({
          ...state.details,
          assessmentConfig: parsedConfig.data,
        })
        targetId = created.id
        setProjectId(targetId)
      }
      if (!approved) {
        const scope = await projectsService.approveScope(
          targetId,
          state.scope,
          validation?.revision,
        )
        client.setQueryData(queryKeys.projects.scope(targetId), scope)
        approved = true
      }
      await saveConfig(targetId, parsedConfig.data)
      void client.invalidateQueries({ queryKey: queryKeys.projects.list() })
      void client.invalidateQueries({ queryKey: queryKeys.projects.detail(targetId) })
      toast.success('Scope approved and project created')
      navigate(`/projects/${targetId}`, {
        replace: true,
        state: { scopeApprovedBanner: true },
      })
    } catch (error) {
      if (approved) setFailed(configSaveError(error))
      else toast.error('Failed to approve scope and create project')
    } finally {
      setSubmitting(false)
    }
  }

  const validationEchoes = [
    { label: 'DNS resolves', ok: validation?.dnsResolves ?? false },
    { label: 'No redirects outside scope', ok: validation?.noOutOfScopeRedirects ?? false },
    { label: 'Private range declared', ok: validation?.privateRangeDeclared ?? false },
    { label: 'No blocked destinations', ok: validation?.noBlockedDestinations ?? false },
  ]

  return (
    <div className="space-y-5">
      <div className="grid gap-5 lg:grid-cols-2">
        <Card className="border-[#1e293b] bg-[#0f172a]">
          <CardHeader className="flex flex-row items-center justify-between border-b border-[#1e293b] px-5 py-4">
            <CardTitle className="text-sm font-semibold text-[#f8fafc]">Project Details</CardTitle>
            <Link
              state={{ draftId: location.state?.draftId ?? location.key }}
              to="/projects/new/details"
              className="inline-flex items-center gap-1 text-xs font-medium text-[#22d3ee] hover:text-[#22d3ee]/80"
            >
              <Edit2 className="h-3 w-3" aria-hidden="true" />
              Edit
            </Link>
          </CardHeader>
          <CardContent className="space-y-2.5 p-5 text-xs">
            <SummaryRow label="Name" value={state.details.name || '—'} />
            <SummaryRow label="Target URL" value={state.details.url || '—'} mono />
            <SummaryRow label="Owner" value={state.details.owner} />
            <SummaryRow label="Environment" value={state.details.environment} />
            <SummaryRow label="Description" value={state.details.description || '—'} />
          </CardContent>
        </Card>

        <Card className="border-[#1e293b] bg-[#0f172a]">
          <CardHeader className="flex flex-row items-center justify-between border-b border-[#1e293b] px-5 py-4">
            <CardTitle className="text-sm font-semibold text-[#f8fafc]">Authorized Scope</CardTitle>
            <Link
              state={{ draftId: location.state?.draftId ?? location.key }}
              to="/projects/new/scope"
              className="inline-flex items-center gap-1 text-xs font-medium text-[#22d3ee] hover:text-[#22d3ee]/80"
            >
              <Edit2 className="h-3 w-3" aria-hidden="true" />
              Edit
            </Link>
          </CardHeader>
          <CardContent className="space-y-3 p-5 text-xs">
            <SummaryRow
              label="Domains"
              value={state.scope.domains.length ? state.scope.domains.join(', ') : '—'}
              mono
            />
            <SummaryRow
              label="CIDRs"
              value={state.scope.cidrs.length ? state.scope.cidrs.join(', ') : '—'}
              mono
            />
            <SummaryRow label="Ports" value={state.scope.ports.join(', ') || '—'} mono />
            <SummaryRow
              label="Paths"
              value={state.scope.paths.length ? state.scope.paths.join(', ') : 'All paths'}
              mono
            />
            <div className="grid grid-cols-2 gap-2 pt-2">
              {validationEchoes.map((row) => (
                <div
                  key={row.label}
                  className="flex items-center justify-between rounded-md border border-[#1e293b] bg-[#090d16] px-2.5 py-1.5"
                >
                  <span className="text-[11px] text-[#94a3b8]">{row.label}</span>
                  {row.ok ? (
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#34d399]" aria-hidden="true" />
                  ) : (
                    <XCircle className="h-3.5 w-3.5 text-[#ef4444]" aria-hidden="true" />
                  )}
                </div>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card className="border-[#1e293b] bg-[#0f172a]">
          <CardHeader className="flex flex-row items-center justify-between border-b border-[#1e293b] px-5 py-4">
            <CardTitle className="text-sm font-semibold text-[#f8fafc]">
              Assessment Config
            </CardTitle>
            <Link
              state={{ draftId: location.state?.draftId ?? location.key }}
              to="/projects/new/config"
              className="inline-flex items-center gap-1 text-xs font-medium text-[#22d3ee] hover:text-[#22d3ee]/80"
            >
              <Edit2 className="h-3 w-3" aria-hidden="true" />
              Edit
            </Link>
          </CardHeader>
          <CardContent className="space-y-2.5 p-5 text-xs">
            <SummaryRow label="Depth" value={state.config.depth} />
            <SummaryRow label="Profile" value={state.config.profile} />
            {requiresAck ? (
              <SummaryRow
                label="Impact Acknowledgement"
                value={state.impactAcknowledged ? 'Acknowledged' : 'Missing'}
              />
            ) : null}
          </CardContent>
        </Card>

        <Card className="border-[#1e293b] bg-[#0f172a]">
          <CardHeader className="flex flex-row items-center justify-between border-b border-[#1e293b] px-5 py-4">
            <CardTitle className="text-sm font-semibold text-[#f8fafc]">
              Scanner Modules & Limits
            </CardTitle>
            <Link
              state={{ draftId: location.state?.draftId ?? location.key }}
              to="/projects/new/config"
              className="inline-flex items-center gap-1 text-xs font-medium text-[#22d3ee] hover:text-[#22d3ee]/80"
            >
              <Edit2 className="h-3 w-3" aria-hidden="true" />
              Edit
            </Link>
          </CardHeader>
          <CardContent className="space-y-3 p-5 text-xs">
            <div className="flex flex-wrap gap-1.5">
              {state.config.modules.map((mod) => (
                <Badge
                  key={mod}
                  variant="outline"
                  className="border-[#1e293b] bg-[#090d16] text-[11px] text-[#f8fafc]"
                >
                  {SCANNER_MODULE_LABELS[mod] ?? mod}
                </Badge>
              ))}
            </div>
            <div className="grid grid-cols-3 gap-2 pt-1">
              <div className="rounded-md border border-[#1e293b] bg-[#090d16] p-2">
                <p className="text-[11px] text-[#94a3b8]">Concurrency</p>
                <p className="font-mono text-xs font-medium text-[#f8fafc]">
                  {state.config.concurrency}
                </p>
              </div>
              <div className="rounded-md border border-[#1e293b] bg-[#090d16] p-2">
                <p className="text-[11px] text-[#94a3b8]">Duration</p>
                <p className="font-mono text-xs font-medium text-[#f8fafc]">
                  {Math.round(state.config.durationSeconds / 60)}m
                </p>
              </div>
              <div className="rounded-md border border-[#1e293b] bg-[#090d16] p-2">
                <p className="text-[11px] text-[#94a3b8]">Rate Limit</p>
                <p className="font-mono text-xs font-medium text-[#f8fafc]">
                  {state.config.rateLimit}/s
                </p>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      {failed && (
        <p role="alert" className="text-sm text-red-400">
          {failed.message}
          {failed.conflict && (
            <Button type="button" onClick={discardDraft}>
              Discard draft and load latest
            </Button>
          )}
        </p>
      )}
      <Button
        type="button"
        disabled={failed?.conflict || !canApprove || submitting}
        onClick={() => void handleApproveAndCreate()}
        className="h-11 w-full bg-[#22d3ee] text-sm font-semibold text-[#090d16] hover:bg-[#22d3ee]/90 disabled:opacity-40"
      >
        {submitting ? (
          <>
            <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden="true" />
            Approving Scope & Creating Project...
          </>
        ) : (
          <>
            <ShieldCheck className="mr-2 h-4 w-4" aria-hidden="true" />
            {failed ? 'Retry save' : 'Approve Scope & Create Project'}
          </>
        )}
      </Button>
    </div>
  )
}

function SummaryRow({
  label,
  value,
  mono = false,
}: {
  label: string
  value: string
  mono?: boolean
}) {
  return (
    <div className="flex items-start justify-between gap-4">
      <span className="shrink-0 text-[#94a3b8]">{label}</span>
      <span className={mono ? 'text-right font-mono text-[#f8fafc]' : 'text-right text-[#f8fafc]'}>
        {value}
      </span>
    </div>
  )
}
