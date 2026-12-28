import { http, HttpResponse } from 'msw'
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'

import { apiClient } from '@/lib/api-client'
import { NotFoundError } from '@/lib/errors'
import { findingsService } from '@/services/findings.service'
import { server } from '../../tests/mocks/server'

vi.mock('@/mocks/demo-data', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/mocks/demo-data')>()
  return { ...actual, isDemo: false }
})

describe('findings.service (MSW)', () => {
  beforeAll(() => {
    apiClient.defaults.baseURL = 'http://localhost/api'
    server.listen({ onUnhandledFrame: 'error' })
  })
  afterEach(() => server.resetHandlers())
  afterAll(() => server.close())

  it('paginates list correctly and throws NotFoundError on 404 getById', async () => {
    const page1 = await findingsService.list({ page: 1, pageSize: 5 })
    const page2 = await findingsService.list({ page: 2, pageSize: 5 })
    expect(page1).toHaveLength(5)
    expect(page2).toHaveLength(5)
    expect(page1[0]?.id).not.toBe(page2[0]?.id)

    await expect(findingsService.getById('FND-MISSING')).rejects.toBeInstanceOf(NotFoundError)
  })

  it('scopes remediation, maps ownership, and sends revisioned changes', async () => {
    const project = crypto.randomUUID(),
      finding = crypto.randomUUID(),
      owner = crypto.randomUUID()
    const path = 'http://localhost/api/projects/' + project
    const detail = path + '/findings/' + finding
    const row = {
      project_id: project,
      finding_id: finding,
      assignee_id: owner,
      id: crypto.randomUUID(),
      status: 'assigned',
      progress: 0,
      revision: 1,
      due_date: '2025-01-01',
      overdue: true,
      rationale: 'Update component',
      updated_at: '2026-12-24T01:00:00Z',
    }
    server.use(
      http.post(detail + '/assign', async ({ request }) => {
        expect(await request.json()).toEqual({
          assignee_id: owner,
          expected_revision: 0,
          due_date: row.due_date,
          rationale: row.rationale,
        })
        return HttpResponse.json(row)
      }),
      http.get(path + '/remediation-tasks', ({ request }) => {
        expect(new URL(request.url).searchParams.get('finding_id')).toBe(finding)
        return HttpResponse.json([row])
      }),
      http.patch(detail + '/remediation', async ({ request }) => {
        expect(await request.json()).toEqual({ expected_revision: 1, progress: 100 })
        return HttpResponse.json({ ...row, status: 'awaiting_review', progress: 100, revision: 2 })
      }),
      http.post(detail + '/remediation/review', async ({ request }) => {
        expect(await request.json()).toEqual({ expected_revision: 2, decision: 'approved' })
        return HttpResponse.json({
          ...row,
          status: 'approved',
          revision: 3,
          progress: 100,
          overdue: false,
        })
      }),
    )
    const task = await findingsService.assign(project, finding, owner, {
      dueDate: row.due_date,
      rationale: row.rationale,
      expectedRevision: 0,
    })
    expect(task).toMatchObject({
      projectId: project,
      findingId: finding,
      assignee: owner,
      dueDate: row.due_date,
      overdue: true,
    })
    expect(await findingsService.listRemediationTasks(project, finding)).toEqual([task])
    expect((await findingsService.updateRemediation(project, finding, 1, 100)).status).toBe(
      'awaiting_review',
    )
    expect((await findingsService.updateRemediation(project, finding, 2, 'approved')).overdue).toBe(
      false,
    )
    server.use(
      http.get(path + '/remediation-tasks', () =>
        HttpResponse.json([{ ...row, project_id: crypto.randomUUID() }]),
      ),
    )
    await expect(findingsService.listRemediationTasks(project, finding)).rejects.toThrow()
  })

  it('compares only the requested batch pair and checks exact outcome counts', async () => {
    const project = crypto.randomUUID(),
      baseline = crypto.randomUUID(),
      followup = crypto.randomUUID()
    const path = 'http://localhost/api/projects/' + project + '/retest'
    const doc = {
      project_id: project,
      baseline_id: baseline,
      followup_id: followup,
      synthetic: true,
      coverage: 'unavailable',
      counts: { new: 0, persistent: 0, candidate_resolved: 0, regressed: 0, unverified: 1 },
      records: [
        {
          outcome: 'unverified',
          baseline_findings: [crypto.randomUUID()],
          followup_findings: [],
          reason: 'Partial follow-up',
        },
      ],
    }
    const compare = () => findingsService.compareBatches(project, baseline, followup)
    server.use(
      http.get(path, ({ request }) => {
        expect(Object.fromEntries(new URL(request.url).searchParams)).toEqual({
          baseline,
          followup,
        })
        return HttpResponse.json(doc)
      }),
    )
    expect(await compare()).toEqual(doc)
    for (const invalid of [
      { ...doc, baseline_id: followup },
      { ...doc, counts: { ...doc.counts, unverified: 0 } },
    ]) {
      server.use(http.get(path, () => HttpResponse.json(invalid)))
      await expect(compare()).rejects.toMatchObject({ status: 502 })
    }
  })

  it('sends explicit review and validates the history scope', async () => {
    const projectId = crypto.randomUUID(),
      id = crypto.randomUUID(),
      batchId = crypto.randomUUID()
    const url = 'http://localhost/api/projects/' + projectId + '/findings/' + id
    const event = {
      project_id: projectId,
      finding_id: id,
      revision: 1,
      from_status: 'open',
      to_status: 'fixed',
      confidence: 'potential',
      actor_id: crypto.randomUUID(),
      timestamp: '2026-12-24T00:00:00Z',
      rationale: 'remediation_verified',
      batch_id: batchId,
      affected_version: '1.0',
      reviewed: true,
      expires_at: null,
      audit_id: crypto.randomUUID(),
    }
    server.use(
      http.patch(url + '/status', async ({ request }) => {
        expect(await request.json()).toEqual({
          expected_revision: 0,
          status: 'fixed',
          batch_id: batchId,
          reviewed: true,
          rationale: event.rationale,
        })
        return HttpResponse.json(event)
      }),
      http.get(url + '/history', () => HttpResponse.json([event])),
    )
    const result = await findingsService.reviewImported(projectId, id, {
      expectedRevision: 0,
      status: 'fixed',
      batchId,
      reviewed: true,
      rationale: event.rationale,
    })
    expect(result).toMatchObject({
      toStatus: 'fixed',
      affectedVersion: '1.0',
      auditId: event.audit_id,
    })
    expect(await findingsService.importedHistory(projectId, id)).toEqual([result])
    server.use(
      http.get(url + '/history', () =>
        HttpResponse.json([{ ...event, project_id: crypto.randomUUID() }]),
      ),
    )
    await expect(findingsService.importedHistory(projectId, id)).rejects.toThrow()
  })

  it('keeps preview warnings and rejects mismatched projects', async () => {
    const projectId = crypto.randomUUID()
    const path = 'http://localhost/api/projects/' + projectId + '/report-imports/preview'
    const actor = crypto.randomUUID()
    const preview = {
      provenance: {
        project_id: projectId,
        actor_id: actor,
        source: 'nuclei_jsonl',
        synthetic: true,
      },
      source_sha256: 'a'.repeat(64),
      parser_version: 'nuclei-jsonl/1.0',
      rejected_lines: [2],
      observations: [{ rule: 'fixture' }],
      coverage: 'unavailable',
      eligible_for_metrics: false,
      import_status: 'partial',
      warnings: ['Line 2: malformed', 'Line 3: duplicate ignored'],
    }
    server.use(
      http.post(path, () =>
        HttpResponse.json(preview, { headers: { 'X-Aegis-Import': 'existing' } }),
      ),
    )
    const send = () =>
      findingsService.previewReport(
        projectId,
        new TextEncoder().encode('{}').buffer,
        'application/jsonl',
      )
    expect(await send()).toEqual({
      source: 'nuclei_jsonl',
      status: 'partial',
      count: 1,
      warnings: preview.warnings,
      rejectedLines: [2],
      duplicates: 1,
      actorId: actor,
      sourceSha256: preview.source_sha256,
      parserVersion: preview.parser_version,
      existing: true,
    })
    server.use(
      http.post(path, () =>
        HttpResponse.json({
          ...preview,
          provenance: { ...preview.provenance, project_id: crypto.randomUUID() },
        }),
      ),
    )
    await expect(send()).rejects.toMatchObject({ status: 502 })
  })

  it('preserves document bytes, partial status and finding provenance', async () => {
    const projectId = crypto.randomUUID()
    const base = 'http://localhost/api/projects/' + projectId
    const batch = {
      id: crypto.randomUUID(),
      project_id: projectId,
      actor_id: crypto.randomUUID(),
      created_at: '2026-12-24T00:00:00Z',
      source: 'nuclei_jsonl',
      source_sha256: 'a'.repeat(64),
      parser_version: 'nuclei-jsonl/1.0',
      status: 'partial',
      warnings: ['Line 2: Malformed UTF-8 JSON'],
      rejected_lines: [2],
      synthetic: true,
      eligible_for_metrics: false,
      coverage: 'unavailable',
      redaction_version: 1,
    }
    const finding = {
      id: crypto.randomUUID(),
      project_id: projectId,
      title: 'Fixture',
      severity: 'medium',
      status: 'open',
      status_revision: 0,
      risk_expires_at: null,
      confidence: 'potential',
      component: 'api',
      scanner: batch.source,
      first_seen: batch.created_at,
      last_seen: batch.created_at,
      assigned_to: null,
      regressed: false,
      synthetic: true,
    }
    const observation = {
      ordinal: 0,
      kind: 'issue',
      finding_id: finding.id,
      evidence_ref: crypto.randomUUID(),
      expires_at: '2027-01-23T00:00:00Z',
      deleted_at: null,
      retention_status: 'available',
      evidence: { rule: 'fixture' },
    }
    const detail = { ...batch, observations: [observation] }
    const documentText = '{"template-id":"fixture"}\n{'
    server.use(
      http.post(base + '/report-imports', async ({ request }) => {
        expect(await request.text()).toBe(documentText)
        expect(request.headers.get('content-type')).toBe('application/jsonl')
        return HttpResponse.json(detail)
      }),
      http.get(base + '/evidence/' + observation.evidence_ref, () =>
        HttpResponse.json(observation),
      ),
      http.delete(
        base + '/evidence/' + observation.evidence_ref,
        () => new HttpResponse(null, { status: 204 }),
      ),
      http.get(base + '/report-imports', () => HttpResponse.json([batch])),
      http.get(base + '/report-imports/' + batch.id, () => HttpResponse.json(detail)),
      http.get(base + '/findings', () => HttpResponse.json([finding])),
      http.get(base + '/findings/' + finding.id, () =>
        HttpResponse.json({ ...finding, batch, observation }),
      ),
    )
    const { replayed, ...saved } = await findingsService.importReport(
      projectId,
      new TextEncoder().encode(documentText).buffer,
      'application/jsonl',
    )
    expect(replayed).toBe(false)
    expect(saved).toMatchObject({
      status: 'partial',
      rejectedLines: [2],
      eligibleForMetrics: false,
    })
    expect(await findingsService.getImport(projectId, batch.id)).toEqual(saved)
    expect(await findingsService.getImportedEvidence(projectId, observation.evidence_ref)).toEqual(
      saved.observations[0],
    )
    await expect(findingsService.getImportedEvidence(projectId, '../report')).rejects.toThrow()
    await findingsService.deleteImportedEvidence(projectId, observation.evidence_ref)
    server.use(
      http.get(base + '/evidence/' + observation.evidence_ref, () =>
        HttpResponse.json({ ...observation, retention_status: 'expired' }),
      ),
    )
    await expect(
      findingsService.getImportedEvidence(projectId, observation.evidence_ref),
    ).rejects.toMatchObject({ status: 502 })
    const [summary] = await findingsService.listImports(projectId)
    const [item] = await findingsService.listImported(projectId)
    expect(item).toMatchObject({ projectId, firstSeen: batch.created_at, synthetic: true })
    expect(await findingsService.getImported(projectId, finding.id)).toEqual({
      ...item,
      batch: summary,
      observation: saved.observations[0],
    })
    const scoped = {
      findings: [finding],
      groups: [],
      total: 250,
      matched: 1,
      offset: 0,
      sources: [batch.source],
    }
    const filters = {
      offset: 0,
      limit: 10,
      severity: 'high',
      confidence: 'potential',
      source: batch.source,
      status: 'open',
      q: 'fixture',
    }
    server.use(
      http.get(base + '/findings', ({ request }) => {
        expect(Object.fromEntries(new URL(request.url).searchParams)).toEqual({
          ...filters,
          offset: '0',
          limit: '10',
          view: 'page',
        })
        return HttpResponse.json(scoped)
      }),
    )
    const result = await findingsService.importedPage(projectId, filters)
    expect(result.findings).toEqual([item])
    expect([result.matched, result.total]).toEqual([1, 250])
    for (const invalid of [
      { ...scoped, findings: [{ ...finding, project_id: crypto.randomUUID() }] },
      { ...scoped, offset: 10 },
      { ...scoped, total: 0 },
      { ...scoped, matched: 2, findings: [finding, finding] },
    ]) {
      server.use(http.get(base + '/findings', () => HttpResponse.json(invalid)))
      await expect(findingsService.importedPage(projectId, filters)).rejects.toMatchObject({
        status: 502,
      })
    }
    const pages = Array.from({ length: 101 }, () => ({ ...finding, id: crypto.randomUUID() }))
    server.use(
      http.get(base + '/finding-groups', () => HttpResponse.json([])),
      http.get(base + '/findings', ({ request }) => {
        const params = new URL(request.url).searchParams
        const offset = Number(params.get('offset'))
        expect(params.get('limit')).toBe('100')
        return HttpResponse.json(pages.slice(offset, offset + 100))
      }),
    )
    expect((await findingsService.importedProject(projectId)).findings.map((r) => r.id)).toEqual(
      pages.map((r) => r.id),
    )
    server.use(
      http.get(base + '/findings', () =>
        HttpResponse.json([{ ...finding, project_id: crypto.randomUUID() }]),
      ),
    )
    await expect(findingsService.listImported(projectId)).rejects.toMatchObject({ status: 502 })
  })

  it('keeps the backend decision and member ratings scoped to the requested project', async () => {
    const projectId = crypto.randomUUID()
    const path = 'http://localhost/api/projects/' + projectId + '/finding-groups'
    const member = {
      finding_id: crypto.randomUUID(),
      batch_id: crypto.randomUUID(),
      ordinal: 0,
      source: 'trivy_json',
      rule: 'DEMO-1',
      confidence: 'potential',
      source_confidence: null,
      source_severity: 'High',
      mapped_severity: 'high',
      cwe: null,
    }
    const group = {
      project_id: projectId,
      group_id: 'a'.repeat(64),
      policy_version: 'correlation/1',
      synthetic: true,
      merge_reason: 'Same package, version and advisory.',
      review_reasons: ['Reported severities disagree.'],
      members: [
        member,
        {
          ...member,
          finding_id: crypto.randomUUID(),
          batch_id: crypto.randomUUID(),
          source_severity: 'Low',
          mapped_severity: 'low',
        },
      ],
    }
    server.use(http.get(path, () => HttpResponse.json([group])))
    const [result] = await findingsService.listGroups(projectId)
    expect(result).toMatchObject({
      mergeReason: group.merge_reason,
      reviewReasons: group.review_reasons,
      members: [
        { sourceSeverity: 'High', mappedSeverity: 'high' },
        { sourceSeverity: 'Low', mappedSeverity: 'low' },
      ],
    })
    server.use(
      http.get(path, () => HttpResponse.json([{ ...group, project_id: crypto.randomUUID() }])),
    )
    await expect(findingsService.listGroups(projectId)).rejects.toMatchObject({ status: 502 })
  })
})
