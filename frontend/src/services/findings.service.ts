import { z } from 'zod'

import { apiClient } from '@/lib/api-client'
import { demoArray } from '@/lib/demo'
import { NotFoundError, NotImplementedError, requireResponse } from '@/lib/errors'
import {
  DEMO_AI_ANALYSIS,
  DEMO_EVIDENCE,
  DEMO_FINDINGS,
  DEMO_FINDING_HISTORY,
  DEMO_REMEDIATION_TASKS,
  DEMO_RETEST_DIFFS,
  isDemo,
} from '@/mocks/demo-data'
import type {
  AiFindingAnalysis,
  Finding,
  FindingConfidence,
  FindingEvidence,
  FindingHistoryEvent,
  FindingSeverity,
  FindingStatus,
  RemediationTask,
  RetestDiffItem,
} from '@/types/domain'

export interface FindingsFilter {
  projectId?: string
  severity?: FindingSeverity
  status?: FindingStatus
  confidence?: FindingConfidence
  scanner?: string
  page?: number
  pageSize?: number
}

// Imported review items have a separate scope from live scan results.
const batch = z
  .object({
    id: z.uuid(),
    project_id: z.uuid(),
    actor_id: z.uuid(),
    created_at: z.string(),
    source: z.string(),
    source_sha256: z.string().regex(/^[a-f0-9]{64}$/),
    parser_version: z.string(),
    status: z.enum(['parsed', 'partial']),
    warnings: z.array(z.string()),
    rejected_lines: z.array(z.number().int().positive()),
    synthetic: z.literal(true),
    eligible_for_metrics: z.literal(false),
    coverage: z.literal('unavailable'),
    redaction_version: z.literal(1),
  })
  .transform((b) => ({
    id: b.id,
    projectId: b.project_id,
    actorId: b.actor_id,
    createdAt: b.created_at,
    source: b.source,
    sourceSha256: b.source_sha256,
    parserVersion: b.parser_version,
    status: b.status,
    warnings: b.warnings,
    rejectedLines: b.rejected_lines,
    synthetic: b.synthetic,
    eligibleForMetrics: b.eligible_for_metrics,
    coverage: b.coverage,
    redactionVersion: b.redaction_version,
  }))
const observation = z
  .object({
    ordinal: z.number().int().min(0).max(63),
    kind: z.enum(['issue', 'inventory', 'review']),
    finding_id: z.uuid().nullable(),
    evidence_ref: z.uuid(),
    expires_at: z.iso.datetime({ offset: true }),
    deleted_at: z.iso.datetime({ offset: true }).nullable(),
    retention_status: z.enum(['available', 'expired', 'deleted', 'withheld']),
    evidence: z.record(z.string(), z.unknown()),
  })
  .refine((row) => (row.kind === 'issue') === (row.finding_id !== null))
  .refine((row) => row.retention_status === 'available' || Object.keys(row.evidence).length === 0)
  .transform(({ finding_id, evidence_ref, expires_at, deleted_at, retention_status, ...row }) => ({
    ...row,
    findingId: finding_id,
    evidenceRef: evidence_ref,
    expiresAt: expires_at,
    deletedAt: deleted_at,
    retentionStatus: retention_status,
  }))

const batchDetail = z.intersection(batch, z.object({ observations: z.array(observation).max(64) }))

const mappedSeverity = z.enum(['critical', 'high', 'medium', 'low', 'info'])
const findingConfidence = z.enum(['potential', 'confirmed', 'informational'])
const reviewStatus = z.enum(['open', 'fixed', 'accepted_risk', 'regressed'])
const transition = z
  .object({
    project_id: z.uuid(),
    finding_id: z.uuid(),
    revision: z.number().int().positive(),
    from_status: reviewStatus,
    to_status: reviewStatus,
    confidence: findingConfidence,
    actor_id: z.uuid().nullable(),
    timestamp: z.iso.datetime({ offset: true }),
    rationale: z.string(),
    batch_id: z.uuid(),
    affected_version: z.string().nullable(),
    reviewed: z.boolean(),
    expires_at: z.iso.datetime({ offset: true }).nullable(),
    audit_id: z.uuid(),
  })
  .transform((t) => ({
    projectId: t.project_id,
    findingId: t.finding_id,
    revision: t.revision,
    fromStatus: t.from_status,
    toStatus: t.to_status,
    confidence: t.confidence,
    actorId: t.actor_id,
    timestamp: t.timestamp,
    rationale: t.rationale,
    batchId: t.batch_id,
    affectedVersion: t.affected_version,
    reviewed: t.reviewed,
    expiresAt: t.expires_at,
    auditId: t.audit_id,
  }))
const importedFinding = z
  .object({
    id: z.uuid(),
    project_id: z.uuid(),
    title: z.string(),
    severity: mappedSeverity,
    status: reviewStatus,
    status_revision: z.number().int().nonnegative(),
    risk_expires_at: z.iso.datetime({ offset: true }).nullable(),
    confidence: findingConfidence,
    component: z.string(),
    scanner: z.string(),
    first_seen: z.string(),
    last_seen: z.string(),
    assigned_to: z.uuid().nullable(),
    regressed: z.boolean(),
    synthetic: z.literal(true),
  })
  .transform(
    ({
      project_id,
      first_seen,
      last_seen,
      assigned_to,
      status,
      status_revision,
      risk_expires_at,
      ...f
    }) =>
      ({
        ...f,
        projectId: project_id,
        firstSeen: first_seen,
        lastSeen: last_seen,
        assignedTo: assigned_to ?? undefined,
        reviewStatus: status,
        statusRevision: status_revision,
        riskExpiresAt: risk_expires_at,
        status: status === 'regressed' ? 'open' : status,
        regressed: f.regressed || status === 'regressed',
      }) satisfies Finding & {
        synthetic: true
        reviewStatus: z.infer<typeof reviewStatus>
        statusRevision: number
        riskExpiresAt: string | null
      },
  )

const groupMember = z
  .object({
    finding_id: z.uuid(),
    batch_id: z.uuid(),
    ordinal: z.number().int().min(0).max(63),
    source: z.string(),
    rule: z.string(),
    confidence: findingConfidence,
    source_confidence: z.string().nullable(),
    source_severity: z.string().nullable(),
    mapped_severity: mappedSeverity.nullable(),
    cwe: z.string().nullable(),
  })
  .transform((m) => ({
    findingId: m.finding_id,
    batchId: m.batch_id,
    ordinal: m.ordinal,
    source: m.source,
    rule: m.rule,
    confidence: m.confidence,
    sourceConfidence: m.source_confidence,
    sourceSeverity: m.source_severity,
    mappedSeverity: m.mapped_severity,
    cwe: m.cwe,
  }))

const findingGroup = z
  .object({
    group_id: z.string().regex(/^[0-9a-f]{64}$/),
    project_id: z.uuid(),
    policy_version: z.literal('correlation/1'),
    synthetic: z.literal(true),
    merge_reason: z.string().min(1),
    review_reasons: z.array(z.string()),
    members: z.array(groupMember).min(1),
  })
  .transform((g) => ({
    groupId: g.group_id,
    projectId: g.project_id,
    policyVersion: g.policy_version,
    synthetic: g.synthetic,
    mergeReason: g.merge_reason,
    reviewReasons: g.review_reasons,
    members: g.members,
  }))

function importBase(projectId: string) {
  if (isDemo) throw new NotImplementedError('Imports are unavailable in demo mode')
  return '/projects/' + z.uuid().parse(projectId)
}

function checked<T>(schema: z.ZodType<T>, data: unknown): T {
  const result = schema.safeParse(data)
  requireResponse(result.success)
  return result.data
}

export type ReportType =
  | 'application/json'
  | 'application/xml'
  | 'application/x-ndjson'
  | 'application/jsonl'
  | 'text/plain'

// Only for consumers that explicitly require a complete collection.
async function collect<T>(
  fetchPage: (offset: number, limit: number) => Promise<T[]>,
  key: (row: T) => string,
) {
  const rows: T[] = []
  const seen = new Set<string>()
  for (let page = 0; page < 1000; page++) {
    const chunk = await fetchPage(rows.length, 100)
    for (const row of chunk) {
      requireResponse(!seen.has(key(row)))
      seen.add(key(row))
      rows.push(row)
    }
    if (chunk.length < 100) return rows
  }
  throw new Error('Project pagination exceeded limit')
}

const taskSchema = z
  .object({
    id: z.uuid(),
    project_id: z.uuid(),
    finding_id: z.uuid(),
    assignee_id: z.uuid().nullable(),
    status: z.enum(['assigned', 'in_progress', 'awaiting_review', 'approved', 'changes_requested']),
    revision: z.int().positive(),
    progress: z.int().min(0).max(100),
    due_date: z.iso.date(),
    rationale: z.string(),
    overdue: z.boolean(),
    updated_at: z.iso.datetime({ offset: true }),
  })
  .transform(({ project_id, finding_id, assignee_id, due_date, updated_at, ...rest }) => ({
    ...rest,
    projectId: project_id,
    findingId: finding_id,
    assignee: assignee_id,
    dueDate: due_date,
    updatedAt: updated_at,
  }))

function taskResult(data: unknown, project: string, finding?: string) {
  const result = checked(taskSchema, data)
  requireResponse(result.projectId === project && (!finding || result.findingId === finding))
  return result
}

const outcome = z.enum(['new', 'persistent', 'candidate_resolved', 'regressed', 'unverified'])
const comparison = z.object({
  project_id: z.uuid(),
  baseline_id: z.uuid(),
  followup_id: z.uuid(),
  synthetic: z.literal(true),
  coverage: z.literal('unavailable'),
  counts: z.record(outcome, z.int().nonnegative()),
  records: z.array(
    z.object({
      outcome,
      reason: z.string().min(1),
      baseline_findings: z.array(z.uuid()),
      followup_findings: z.array(z.uuid()),
    }),
  ),
})

const importedPage = z.object({
  findings: z.array(importedFinding),
  groups: z.array(findingGroup),
  total: z.int().nonnegative(),
  matched: z.int().nonnegative(),
  offset: z.int().nonnegative(),
  sources: z.array(z.string()),
})

export const findingsService = {
  async importedPage(
    projectId: string,
    filters: {
      offset: number
      limit: number
      severity?: string
      status?: string
      source?: string
      confidence?: string
      q?: string
    },
    signal?: AbortSignal,
  ) {
    const { data } = await apiClient.get<unknown>(importBase(projectId) + '/findings', {
      params: { ...filters, view: 'page' },
      signal,
    })
    const page = checked(importedPage, data)
    const ids = new Set(page.findings.map((row) => row.id))
    const last = Math.max(0, Math.ceil(page.matched / filters.limit) - 1) * filters.limit
    requireResponse(
      page.matched <= page.total &&
        page.offset === Math.min(last, filters.offset) &&
        page.findings.length === Math.min(filters.limit, page.matched - page.offset) &&
        ids.size === page.findings.length &&
        page.findings.every(
          (row) => row.projectId === projectId && page.sources.includes(row.scanner),
        ) &&
        page.groups.every(
          (group) =>
            group.projectId === projectId && group.members.some((m) => ids.has(m.findingId)),
        ),
    )
    return page
  },
  async comparisonBatches(project: string, signal?: AbortSignal) {
    return collect(
      (offset, limit) => findingsService.listImports(project, offset, limit, signal),
      (b) => b.id,
    )
  },
  async compareBatches(project: string, baseline: string, followup: string) {
    const { data } = await apiClient.get<unknown>(importBase(project) + '/retest', {
      params: { baseline: z.uuid().parse(baseline), followup: z.uuid().parse(followup) },
    })
    const result = checked(comparison, data)
    requireResponse(
      result.project_id === project &&
        result.baseline_id === baseline &&
        result.followup_id === followup,
    )
    requireResponse(
      outcome.options.every(
        (k) => result.counts[k] === result.records.filter((r) => r.outcome === k).length,
      ),
    )
    return result
  },
  async importedProject(projectId: string) {
    const [findings, groups] = await Promise.all([
      collect(
        (offset, limit) => findingsService.listImported(projectId, offset, limit),
        (row) => row.id,
      ),
      collect(
        (offset, limit) => findingsService.listGroups(projectId, offset, limit),
        (row) => row.groupId,
      ),
    ])
    return { findings, groups }
  },
  async previewReport(projectId: string, document: ArrayBuffer, mediaType: ReportType) {
    const { data, headers } = await apiClient.post<unknown>(
      importBase(projectId) + '/report-imports/preview',
      document,
      { headers: { 'Content-Type': mediaType } },
    )
    const result = checked(
      z.object({
        provenance: z.object({
          project_id: z.literal(projectId),
          actor_id: z.uuid(),
          source: z.string(),
          synthetic: z.literal(true),
        }),
        source_sha256: z.string().regex(/^[a-f0-9]{64}$/),
        parser_version: z.string().min(1),
        rejected_lines: z.array(z.int().positive()).default([]),
        eligible_for_metrics: z.literal(false),
        coverage: z.literal('unavailable'),
        warnings: z.array(z.string()),
        import_status: z.enum(['parsed', 'partial']).default('parsed'),
        observations: z.array(z.unknown()),
        inventory: z.array(z.unknown()).optional(),
      }),
      data,
    )
    const count = result.observations.length + (result.inventory?.length ?? 0)
    requireResponse(count <= 64)
    return {
      existing: headers['x-aegis-import'] === 'existing',
      actorId: result.provenance.actor_id,
      sourceSha256: result.source_sha256,
      parserVersion: result.parser_version,
      rejectedLines: result.rejected_lines,
      duplicates: result.warnings.filter((w) =>
        /^(Duplicate (observation|instance) at |Repeated asset at index |Line \d+: duplicate ignored$)/.test(
          w,
        ),
      ).length,
      source: result.provenance.source,
      warnings: result.warnings,
      status: result.import_status,
      count,
    }
  },
  async importReport(projectId: string, document: ArrayBuffer, mediaType: ReportType) {
    const { data, headers } = await apiClient.post<unknown>(
      importBase(projectId) + '/report-imports',
      document,
      { headers: { 'Content-Type': mediaType } },
    )
    const result = checked(batchDetail, data)
    requireResponse(result.projectId === projectId)
    return { ...result, replayed: headers['x-aegis-import'] === 'replayed' }
  },
  async listImports(projectId: string, offset = 0, limit = 50, signal?: AbortSignal) {
    const { data } = await apiClient.get<unknown>(importBase(projectId) + '/report-imports', {
      signal,
      params: { offset, limit },
    })
    const results = checked(z.array(batch), data)
    requireResponse(results.every((row) => row.projectId === projectId))
    return results
  },
  async getImport(projectId: string, id: string) {
    const { data } = await apiClient.get<unknown>(
      importBase(projectId) + '/report-imports/' + z.uuid().parse(id),
    )
    const result = checked(batchDetail, data)
    requireResponse(result.projectId === projectId && result.id === id)
    return result
  },
  async getImportedEvidence(projectId: string, ref: string) {
    const { data } = await apiClient.get<unknown>(
      importBase(projectId) + '/evidence/' + z.uuid().parse(ref),
    )
    const item = checked(observation, data)
    requireResponse(item.evidenceRef === ref && item.retentionStatus === 'available')
    return item
  },
  async deleteImportedEvidence(projectId: string, ref: string) {
    await apiClient.delete(importBase(projectId) + '/evidence/' + z.uuid().parse(ref))
  },
  async listGroups(projectId: string, offset = 0, limit = 50) {
    const { data } = await apiClient.get<unknown>(importBase(projectId) + '/finding-groups', {
      params: { offset, limit },
    })
    const groups = checked(z.array(findingGroup), data)
    requireResponse(groups.every((group) => group.projectId === projectId))
    return groups
  },
  async reviewImported(
    projectId: string,
    id: string,
    input: {
      expectedRevision: number
      status: z.infer<typeof reviewStatus>
      batchId: string
      reviewed: boolean
      rationale: string
      expiresAt?: string
    },
  ) {
    const { data } = await apiClient.patch<unknown>(
      importBase(projectId) + '/findings/' + z.uuid().parse(id) + '/status',
      {
        expected_revision: input.expectedRevision,
        status: input.status,
        batch_id: input.batchId,
        reviewed: input.reviewed,
        rationale: input.rationale,
        expires_at: input.expiresAt,
      },
    )
    const row = checked(transition, data)
    requireResponse(
      row.projectId === projectId &&
        row.findingId === id &&
        row.revision === input.expectedRevision + 1 &&
        row.batchId === input.batchId &&
        row.toStatus === input.status,
    )
    return row
  },
  async importedHistory(projectId: string, id: string, after = 0, limit = 50) {
    const { data } = await apiClient.get<unknown>(
      importBase(projectId) + '/findings/' + z.uuid().parse(id) + '/history',
      { params: { after, limit } },
    )
    const rows = checked(z.array(transition), data)
    requireResponse(rows.every((row) => row.projectId === projectId && row.findingId === id))
    return rows
  },
  async listImported(projectId: string, offset = 0, limit = 50) {
    const { data } = await apiClient.get<unknown>(importBase(projectId) + '/findings', {
      params: { offset, limit },
    })
    const results = checked(z.array(importedFinding), data)
    requireResponse(results.every((row) => row.projectId === projectId))
    return results
  },
  async getImported(projectId: string, id: string) {
    const { data } = await apiClient.get<unknown>(
      importBase(projectId) + '/findings/' + z.uuid().parse(id),
    )
    const result = checked(z.intersection(importedFinding, z.object({ batch, observation })), data)
    requireResponse(
      result.id === id &&
        result.projectId === projectId &&
        result.batch.projectId === projectId &&
        result.observation.findingId === id,
    )
    return result
  },

  async list(filters?: FindingsFilter): Promise<Finding[]> {
    if (isDemo) {
      const filtered = DEMO_FINDINGS.filter((f) => {
        if (filters?.projectId && f.projectId !== filters.projectId) return false
        if (filters?.severity && f.severity !== filters.severity) return false
        if (filters?.status && f.status !== filters.status) return false
        if (filters?.confidence && f.confidence !== filters.confidence) return false
        if (filters?.scanner && f.scanner !== filters.scanner) return false
        return true
      })
      if (filters?.page !== undefined && filters?.pageSize !== undefined) {
        const start = (Math.max(1, filters.page) - 1) * filters.pageSize
        return demoArray(filtered.slice(start, start + filters.pageSize))
      }
      return demoArray(filtered)
    }
    const { data } = await apiClient.get<Finding[]>('/findings', { params: filters })
    return data
  },

  async getById(findingId: string): Promise<Finding> {
    if (isDemo) {
      const found = DEMO_FINDINGS.find((f) => f.id === findingId)
      if (!found) throw new NotFoundError(`Finding ${findingId} not found`)
      return { ...found, _demo: true } as Finding & { _demo: true }
    }
    const { data } = await apiClient.get<Finding>(`/findings/${findingId}`)
    return data
  },

  async getEvidence(findingId: string): Promise<FindingEvidence[]> {
    if (isDemo) {
      const items = DEMO_EVIDENCE[findingId] ?? [
        {
          findingId,
          kind: 'scanner_output',
          content: `Normalized scanner evidence record for ${findingId}`,
          redacted: ['Authorization header'],
        },
      ]
      return demoArray(items)
    }
    const { data } = await apiClient.get<FindingEvidence[]>(`/findings/${findingId}/evidence`)
    return data
  },

  async getAiAnalysis(findingId: string): Promise<AiFindingAnalysis | null> {
    if (isDemo) {
      const analysis = DEMO_AI_ANALYSIS[findingId] ?? {
        findingId,
        impact:
          'Advisory impact summary generated from normalized scanner evidence for this finding.',
        priorityRationale: 'Prioritized based on confirmed exposure and affected component.',
        remediationSteps: [
          'Validate input and enforce strict output encoding or authorization checks.',
          'Add regression test coverage for the affected endpoint.',
        ],
        verificationInstructions: 'Re-run the originating scanner module against the target.',
      }
      return { ...analysis, _demo: true } as AiFindingAnalysis & { _demo: true }
    }
    const { data } = await apiClient.get<AiFindingAnalysis | null>(
      `/findings/${findingId}/ai-analysis`,
    )
    return data
  },

  async getHistory(findingId: string): Promise<FindingHistoryEvent[]> {
    if (isDemo) {
      const finding = DEMO_FINDINGS.find((f) => f.id === findingId)
      const items =
        DEMO_FINDING_HISTORY[findingId] ??
        (finding
          ? [
              {
                id: `hist-${findingId}-1`,
                findingId,
                event: 'First detected',
                actor: finding.scanner,
                timestamp: finding.firstSeen,
              },
            ]
          : [])
      return demoArray(items)
    }
    const { data } = await apiClient.get<FindingHistoryEvent[]>(`/findings/${findingId}/history`)
    return data
  },

  async updateStatus(findingId: string, status: FindingStatus): Promise<Finding> {
    if (isDemo) {
      const found = DEMO_FINDINGS.find((f) => f.id === findingId)
      if (!found) throw new NotFoundError(`Finding ${findingId} not found`)
      return { ...found, status, _demo: true } as Finding & { _demo: true }
    }
    const { data } = await apiClient.patch<Finding>(`/findings/${findingId}`, { status })
    return data
  },

  async assign(
    project: string,
    findingId: string,
    assignee: string,
    options?: { expectedRevision: number; dueDate: string; rationale: string },
  ) {
    if (isDemo)
      return {
        id: 'rem-' + Date.now().toString(36),
        findingId,
        assignee,
        status: 'pending',
        _demo: true,
      } satisfies RemediationTask & { _demo: true }
    if (!options) throw new Error('Due date, rationale and revision required')
    const { data } = await apiClient.post<unknown>(
      importBase(project) + '/findings/' + z.uuid().parse(findingId) + '/assign',
      {
        expected_revision: options.expectedRevision,
        assignee_id: z.uuid().parse(assignee),
        due_date: options.dueDate,
        rationale: options.rationale,
      },
    )
    const result = taskResult(data, project, findingId)
    requireResponse(
      result.assignee === assignee && result.revision === options.expectedRevision + 1,
    )
    return result
  },

  async remediationMembers(project: string) {
    const { data } = await apiClient.get<unknown>(importBase(project) + '/remediation-members')
    return checked(z.array(z.object({ id: z.uuid(), name: z.string() })), data)
  },

  async listRemediationTasks(project: string, finding?: string) {
    if (isDemo) return demoArray(DEMO_REMEDIATION_TASKS)
    return collect(
      async (offset, limit) => {
        const { data } = await apiClient.get<unknown>(importBase(project) + '/remediation-tasks', {
          params: { offset, limit, finding_id: finding },
        })
        return checked(z.array(z.unknown()), data).map((row) => taskResult(row, project, finding))
      },
      (row) => row.id,
    )
  },

  async updateRemediation(
    project: string,
    finding: string,
    revision: number,
    change: number | 'approved' | 'changes_requested',
  ) {
    const path = importBase(project) + '/findings/' + z.uuid().parse(finding) + '/remediation'
    const { data } =
      typeof change === 'number'
        ? await apiClient.patch<unknown>(path, { expected_revision: revision, progress: change })
        : await apiClient.post<unknown>(path + '/review', {
            expected_revision: revision,
            decision: change,
          })
    const result = taskResult(data, project, finding)
    requireResponse(result.revision === revision + 1)
    return result
  },

  async getRetestDiff(projectId?: string): Promise<RetestDiffItem[]> {
    if (isDemo) {
      const items = projectId
        ? DEMO_RETEST_DIFFS.filter((item) => item.projectId === projectId)
        : DEMO_RETEST_DIFFS
      return demoArray(items)
    }
    throw new NotImplementedError('Select two saved batches for comparison')
  },
}
