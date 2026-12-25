// Run after a non-demo production build. Every request is fulfilled locally or fails.
import { randomUUID } from 'node:crypto'
import { chromium, expect } from '@playwright/test'
import { fileURLToPath } from 'node:url'

const origin = 'http://127.0.0.1:8765'
const project = randomUUID(),
  actor = randomUUID(),
  finding = randomUUID()
const base = '/api/v1/projects/' + project
const batches = ['parsed', 'partial', 'parsed'].map((status, i) => ({
  id: randomUUID(),
  project_id: project,
  actor_id: actor,
  created_at: '2026-12-2' + i + 'T01:00:00Z',
  source: 'trivy_json',
  source_sha256: 'a'.repeat(64),
  parser_version: 'dependency-json/1.0',
  status,
  warnings: [],
  rejected_lines: [],
  synthetic: true,
  eligible_for_metrics: false,
  coverage: 'unavailable',
  redaction_version: 1,
}))
const baseline = batches[0],
  timestamp = baseline.created_at
const browser = await chromium.launch()
try {
  const page = await browser.newPage({ serviceWorkers: 'block', offline: true })
  const unexpected = []
  let writes = 0
  await page.route('**/*', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname
    const method = request.method()
    const reply = (json) => route.fulfill({ json })
    if (url.origin === origin && method === 'GET') {
      if (path === '/retest/' + project || /^\/assets\/[\w.-]+$/.test(path)) {
        return route.fulfill({
          path: fileURLToPath(
            new URL(
              '../dist' + (path.startsWith('/assets/') ? path : '/index.html'),
              import.meta.url,
            ),
          ),
        })
      }
      if (path === '/api/v1/capabilities')
        return reply({
          local_only: true,
          network_testing: false,
          scan_jobs: false,
          external_ai: false,
        })
      if (path === '/api/v1/auth/me')
        return reply({
          id: actor,
          name: 'Reviewer',
          email: 'reviewer@example.invalid',
          role: 'head',
        })
      if (path === '/api/v1/projects')
        return reply([
          {
            id: project,
            name: 'Synthetic',
            url: 'https://example.invalid',
            environment: 'staging',
            owner_id: actor,
            status: 'active',
            created_at: timestamp,
          },
        ])
      if (path === base + '/report-imports') return reply(batches)
      if (path === base + '/retest') {
        const followup = url.searchParams.get('followup')
        const partial = followup === batches[1].id
        return reply({
          project_id: project,
          baseline_id: baseline.id,
          followup_id: followup,
          synthetic: true,
          coverage: 'unavailable',
          counts: {
            new: 0,
            persistent: 0,
            regressed: 0,
            unverified: partial ? 1 : 0,
            candidate_resolved: partial ? 0 : 1,
          },
          records: [
            {
              outcome: partial ? 'unverified' : 'candidate_resolved',
              reason: partial ? 'Partial evidence' : 'Independent review required',
              baseline_findings: [finding],
              followup_findings: [],
            },
          ],
        })
      }
      if (path === base + '/findings/' + finding)
        return reply({
          id: finding,
          project_id: project,
          title: 'Synthetic',
          severity: 'high',
          status: writes ? 'fixed' : 'open',
          status_revision: writes,
          risk_expires_at: null,
          confidence: 'potential',
          component: 'demo',
          scanner: 'trivy_json',
          first_seen: timestamp,
          last_seen: timestamp,
          assigned_to: null,
          regressed: false,
          synthetic: true,
          batch: baseline,
          observation: {
            ordinal: 0,
            kind: 'issue',
            finding_id: finding,
            evidence_ref: randomUUID(),
            expires_at: '2030-01-01T00:00:00Z',
            deleted_at: null,
            retention_status: 'available',
            evidence: {},
          },
        })
    }
    if (
      url.origin === origin &&
      method === 'PATCH' &&
      path === base + '/findings/' + finding + '/status'
    ) {
      const input = request.postDataJSON()
      expect(input).toEqual({
        batch_id: baseline.id,
        expected_revision: 0,
        status: 'fixed',
        reviewed: true,
        rationale: 'remediation_verified',
      })
      writes++
      return reply({
        project_id: project,
        finding_id: finding,
        batch_id: baseline.id,
        revision: writes,
        from_status: 'open',
        to_status: 'fixed',
        reviewed: true,
        confidence: 'potential',
        timestamp,
        actor_id: actor,
        rationale: input.rationale,
        affected_version: '1',
        expires_at: null,
        audit_id: randomUUID(),
      })
    }
    unexpected.push(method)
    return route.abort()
  })
  await page.goto(origin + '/retest/' + project)
  await page.getByLabel('Baseline').selectOption(baseline.id)
  await page.getByLabel('Follow-up').selectOption(batches[1].id)
  await expect(page.getByText('Partial evidence')).toBeVisible()
  const confirm = page.getByRole('button', { name: 'Confirm reviewed fix' })
  await expect(confirm).toHaveCount(0)
  await page.getByLabel('Follow-up').selectOption(batches[2].id)
  await confirm.click()
  expect(writes).toBe(0)
  await page.getByRole('checkbox', { name: /independently verified/ }).check()
  await confirm.click()
  await expect(page.getByText('Current status: fixed')).toBeVisible()
  expect(writes).toBe(1)
  expect(unexpected).toEqual([])
  console.log(
    'PASS offline Chromium',
    browser.version(),
    'partial withheld, explicit review, one PATCH, zero unexpected requests',
  )
} finally {
  await browser.close()
}
