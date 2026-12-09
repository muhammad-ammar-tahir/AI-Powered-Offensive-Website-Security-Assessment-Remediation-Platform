import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  ArrowLeft,
  History,
  Lock,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  UserPlus,
} from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { toast } from 'sonner'

import { AiAdvisoryLabel } from '@/components/shared/AiAdvisoryLabel'
import { ConfidenceBadge, type ConfidenceLevel } from '@/components/shared/ConfidenceBadge'
import { ConfirmDialog } from '@/components/shared/ConfirmDialog'
import { CopyableId } from '@/components/shared/CopyableId'
import { LoadingSkeleton } from '@/components/shared/LoadingSkeleton'
import { SeverityBadge } from '@/components/shared/SeverityBadge'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { AssignFindingDialog } from '@/features/findings/components/AssignFindingDialog'
import { formatRelativeTime } from '@/lib/formatters'
import { queryKeys } from '@/lib/query-keys'
import { findingsService } from '@/services/findings.service'
import type { EvidenceKind, FindingConfidence, FindingStatus } from '@/types/domain'

const CONFIDENCE_MAP: Record<FindingConfidence, ConfidenceLevel> = {
  confirmed: 'Confirmed',
  potential: 'Potential',
  informational: 'Informational',
}

const CONFIDENCE_TEXT: Record<FindingConfidence, string> = {
  confirmed: 'Confirmed by response diff',
  potential: 'Potential — requires manual verification',
  informational: 'Informational observation',
}

const STATUS_META: Record<FindingStatus, { label: string; classes: string }> = {
  open: {
    label: 'Open',
    classes: 'border-[#ef4444]/40 bg-[#ef4444]/15 text-[#ef4444]',
  },
  in_remediation: {
    label: 'In Remediation',
    classes: 'border-[#fbbf24]/40 bg-[#fbbf24]/15 text-[#fbbf24]',
  },
  fixed: {
    label: 'Fixed',
    classes: 'border-[#34d399]/40 bg-[#34d399]/15 text-[#34d399]',
  },
  accepted_risk: {
    label: 'Accepted Risk',
    classes: 'border-[#334155] bg-[#162033] text-[#94a3b8]',
  },
}

function renderHighlightedEvidence(content: string, payload?: string) {
  if (!payload) return content
  const idx = content.indexOf(payload)
  if (idx === -1) return content
  const before = content.slice(0, idx)
  const after = content.slice(idx + payload.length)
  return (
    <>
      {before}
      <mark className="rounded bg-[#fbbf24]/25 px-1 text-[#fbbf24]">{payload}</mark>
      {after}
    </>
  )
}

export function FindingDetailPage() {
  const { findingId = '' } = useParams<{ findingId: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()

  const [assignOpen, setAssignOpen] = useState(false)
  const [acceptRiskOpen, setAcceptRiskOpen] = useState(false)
  const [updatingRisk, setUpdatingRisk] = useState(false)

  const findingQuery = useQuery({
    queryKey: queryKeys.findings.detail(findingId),
    queryFn: () => findingsService.getById(findingId),
    enabled: Boolean(findingId),
  })

  const evidenceQuery = useQuery({
    queryKey: queryKeys.findings.evidence(findingId),
    queryFn: () => findingsService.getEvidence(findingId),
    enabled: Boolean(findingId),
  })

  const aiQuery = useQuery({
    queryKey: queryKeys.findings.aiAnalysis(findingId),
    queryFn: () => findingsService.getAiAnalysis(findingId),
    enabled: Boolean(findingId),
  })

  const historyQuery = useQuery({
    queryKey: queryKeys.findings.history(findingId),
    queryFn: () => findingsService.getHistory(findingId),
    enabled: Boolean(findingId),
  })

  if (findingQuery.isLoading) {
    return (
      <div className="space-y-6">
        <LoadingSkeleton variant="card" count={2} />
        <LoadingSkeleton variant="table-row" count={5} columns={3} />
      </div>
    )
  }

  if (findingQuery.error || !findingQuery.data) {
    return (
      <div
        role="alert"
        className="flex flex-col items-center justify-center rounded-xl border border-[#ef4444]/40 bg-[#0f172a] px-6 py-10 text-center"
      >
        <AlertTriangle className="h-6 w-6 text-[#ef4444]" aria-hidden="true" />
        <h2 className="mt-3 text-base font-semibold text-[#f8fafc]">Finding not found</h2>
        <p className="mt-1 font-mono text-xs text-[#94a3b8]">FINDING_DETAIL_FETCH_FAILED</p>
        <Button
          type="button"
          onClick={() => void findingQuery.refetch()}
          className="mt-4 bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
        >
          <RotateCcw className="mr-1.5 h-4 w-4" aria-hidden="true" />
          Retry
        </Button>
      </div>
    )
  }

  const finding = findingQuery.data
  const evidenceList = evidenceQuery.data ?? []
  const byKind = new Map(evidenceList.map((e) => [e.kind, e]))
  const reqResEvidence = byKind.get('request_response')
  const statusMeta = STATUS_META[finding.status]

  const handleMarkAcceptedRisk = async () => {
    setUpdatingRisk(true)
    try {
      const updated = await findingsService.updateStatus(finding.id, 'accepted_risk')
      queryClient.setQueryData(queryKeys.findings.detail(findingId), updated)
      await queryClient.invalidateQueries({ queryKey: queryKeys.findings.all })
      toast.success(`Marked ${finding.id} as Accepted Risk`)
      setAcceptRiskOpen(false)
    } catch {
      toast.error('Failed to update finding status')
    } finally {
      setUpdatingRisk(false)
    }
  }

  const renderEvidenceTab = (kind: EvidenceKind, emptyMsg: string) => {
    const item = byKind.get(kind)
    if (!item) {
      return (
        <div className="rounded-lg border border-[#1e293b] bg-[#090d16] p-4 text-xs text-[#94a3b8]">
          {emptyMsg}
        </div>
      )
    }
    return (
      <div className="space-y-3">
        <pre className="overflow-x-auto rounded-lg border border-[#1e293b] bg-[#090d16] p-4 font-mono text-xs leading-relaxed text-[#f8fafc]">
          {renderHighlightedEvidence(item.content, item.highlightedPayload)}
        </pre>
        {item.redacted.length > 0 ? (
          <div className="flex items-center gap-2 rounded-lg border border-[#1e293b] bg-[#090d16] px-3 py-2 text-xs text-[#94a3b8]">
            <Lock className="h-3.5 w-3.5 shrink-0 text-[#22d3ee]" aria-hidden="true" />
            <span>Redacted: {item.redacted.join(', ')}</span>
          </div>
        ) : null}
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 border-b border-[#1e293b] pb-5 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0 space-y-2.5">
          <Link
            to="/findings"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[#94a3b8] hover:text-[#22d3ee]"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Findings
          </Link>

          <div className="flex flex-wrap items-center gap-2.5">
            <SeverityBadge severity={finding.severity} />
            <ConfidenceBadge confidence={CONFIDENCE_MAP[finding.confidence]} />
            <Badge
              variant="outline"
              className={`rounded-full text-[11px] font-medium ${statusMeta.classes}`}
            >
              {statusMeta.label}
            </Badge>
            <CopyableId value={finding.id} label="Finding ID" />
            {finding.regressed ? (
              <Badge className="border border-[#ef4444]/50 bg-[#ef4444]/20 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-[#ef4444]">
                REGRESSED
              </Badge>
            ) : null}
          </div>

          <h1 className="text-xl font-bold tracking-tight text-[#f8fafc] sm:text-2xl">
            {finding.title}
          </h1>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="outline"
            onClick={() => setAssignOpen(true)}
            className="border-[#1e293b] bg-[#0f172a] text-xs text-[#f8fafc] hover:bg-[#162033]"
          >
            <UserPlus className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            Assign to Developer
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => setAcceptRiskOpen(true)}
            className="border-[#ef4444]/40 bg-[#ef4444]/10 text-xs text-[#ef4444] hover:bg-[#ef4444]/20"
          >
            <ShieldCheck className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            Mark Accepted Risk
          </Button>
          <Button
            type="button"
            onClick={() => navigate('/retesting')}
            className="bg-[#22d3ee] text-xs font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
          >
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            Retest
          </Button>
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-12">
        <Card className="border-[#1e293b] bg-[#0f172a] lg:col-span-7">
          <CardHeader className="border-b border-[#1e293b] px-5 py-4">
            <CardTitle className="text-base font-semibold text-[#f8fafc]">Evidence</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 p-5">
            <Tabs defaultValue="request_response" className="w-full">
              <TabsList className="grid w-full grid-cols-4 bg-[#090d16]">
                <TabsTrigger value="request_response" className="text-xs">
                  Request/Response
                </TabsTrigger>
                <TabsTrigger value="screenshot" className="text-xs">
                  Screenshot
                </TabsTrigger>
                <TabsTrigger value="scanner_output" className="text-xs">
                  Scanner Output
                </TabsTrigger>
                <TabsTrigger value="repro_steps" className="text-xs">
                  Repro Steps
                </TabsTrigger>
              </TabsList>

              <TabsContent value="request_response" className="mt-4">
                {reqResEvidence
                  ? renderEvidenceTab('request_response', '')
                  : renderEvidenceTab(
                      'scanner_output',
                      'No raw HTTP request/response artifact captured for this finding.',
                    )}
              </TabsContent>

              <TabsContent value="screenshot" className="mt-4">
                {renderEvidenceTab(
                  'screenshot',
                  'No browser screenshot artifact captured for this finding.',
                )}
              </TabsContent>

              <TabsContent value="scanner_output" className="mt-4">
                {renderEvidenceTab(
                  'scanner_output',
                  'No raw scanner output available for this finding.',
                )}
              </TabsContent>

              <TabsContent value="repro_steps" className="mt-4">
                {renderEvidenceTab(
                  'repro_steps',
                  'No reproduction steps recorded for this finding.',
                )}
              </TabsContent>
            </Tabs>

            <div className="grid gap-3 border-t border-[#1e293b] pt-4 text-xs sm:grid-cols-3">
              <div>
                <p className="text-[#94a3b8]">Affected asset</p>
                <p className="mt-0.5 font-mono text-[#f8fafc]">{finding.component}</p>
              </div>
              <div>
                <p className="text-[#94a3b8]">Scanner</p>
                <p className="mt-0.5 font-mono text-[#f8fafc]">{finding.scanner}</p>
              </div>
              <div>
                <p className="text-[#94a3b8]">Confidence</p>
                <p className="mt-0.5 text-[#f8fafc]">{CONFIDENCE_TEXT[finding.confidence]}</p>
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className="border-[#1e293b] border-t-2 border-t-[#a78bfa] bg-[#0f172a] lg:col-span-5">
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 border-b border-[#1e293b] px-5 py-4">
            <CardTitle className="flex items-center gap-2 text-base font-semibold text-[#f8fafc]">
              <Sparkles className="h-4 w-4 text-[#a78bfa]" aria-hidden="true" />
              AI Analysis
            </CardTitle>
            <AiAdvisoryLabel />
          </CardHeader>
          <CardContent className="space-y-4 p-5 text-xs">
            {aiQuery.data ? (
              <>
                <div className="space-y-1">
                  <h3 className="font-semibold text-[#f8fafc]">Impact</h3>
                  <p className="leading-relaxed text-[#94a3b8]">{aiQuery.data.impact}</p>
                </div>

                <div className="space-y-1">
                  <h3 className="font-semibold text-[#f8fafc]">Priority rationale</h3>
                  <p className="leading-relaxed text-[#94a3b8]">{aiQuery.data.priorityRationale}</p>
                </div>

                <div className="space-y-1.5">
                  <h3 className="font-semibold text-[#f8fafc]">Remediation steps</h3>
                  <ol className="list-decimal space-y-1.5 pl-4 leading-relaxed text-[#94a3b8]">
                    {aiQuery.data.remediationSteps.map((step, idx) => (
                      <li key={idx}>{step}</li>
                    ))}
                  </ol>
                </div>

                <div className="space-y-1 rounded-lg border border-[#1e293b] bg-[#090d16] p-3">
                  <h3 className="font-semibold text-[#f8fafc]">Verification instructions</h3>
                  <p className="leading-relaxed text-[#94a3b8]">
                    {aiQuery.data.verificationInstructions}
                  </p>
                </div>
              </>
            ) : (
              <p className="text-[#94a3b8]">No AI analysis generated for this finding yet.</p>
            )}

            <p className="border-t border-[#1e293b] pt-3 text-[11px] text-[#94a3b8]">
              AI output is advisory. Confirmation is based on scanner evidence only.
            </p>
          </CardContent>
        </Card>
      </div>

      <Card className="border-[#1e293b] bg-[#0f172a]">
        <CardHeader className="border-b border-[#1e293b] px-5 py-4">
          <CardTitle className="flex items-center gap-2 text-base font-semibold text-[#f8fafc]">
            <History className="h-4 w-4 text-[#22d3ee]" aria-hidden="true" />
            Finding History
          </CardTitle>
        </CardHeader>
        <CardContent className="p-5">
          {(historyQuery.data ?? []).length === 0 ? (
            <p className="text-xs text-[#94a3b8]">No history events recorded.</p>
          ) : (
            <ol className="space-y-3">
              {(historyQuery.data ?? []).map((item) => (
                <li
                  key={item.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#1e293b] bg-[#090d16] px-4 py-2.5 text-xs"
                >
                  <div className="flex items-center gap-2.5">
                    <span className="h-2 w-2 rounded-full bg-[#22d3ee]" aria-hidden="true" />
                    <span className="font-medium text-[#f8fafc]">{item.event}</span>
                    <span className="text-[#94a3b8]">by {item.actor}</span>
                  </div>
                  <span className="font-mono text-[#94a3b8] tabular-nums">
                    {formatRelativeTime(item.timestamp)}
                  </span>
                </li>
              ))}
            </ol>
          )}
        </CardContent>
      </Card>

      <AssignFindingDialog finding={finding} open={assignOpen} onOpenChange={setAssignOpen} />

      <ConfirmDialog
        open={acceptRiskOpen}
        onOpenChange={setAcceptRiskOpen}
        title="Mark Finding as Accepted Risk"
        description={`This will suppress active remediation alerts for "${finding.title}".`}
        confirmText={finding.title}
        confirmLabel="Mark Accepted Risk"
        destructive
        loading={updatingRisk}
        onConfirm={handleMarkAcceptedRisk}
      />
    </div>
  )
}
