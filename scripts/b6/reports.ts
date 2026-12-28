import { spawnSync } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { readFileSync, statSync, writeFileSync, existsSync } from 'node:fs'
import { expect, type Browser, type Page } from '@playwright/test'

export async function verifyReports(
  browser: Browser,
  origin: string,
  upstream: string,
  login: (page: Page, role: 'head' | 'developer') => Promise<void>,
  record: (s: string) => void,
) {
  const api = origin + '/api/v1'
  let blocked = 0
  async function session(role: 'head' | 'developer') {
    const page = await browser.newPage({ serviceWorkers: 'block' })
    page.setDefaultTimeout(15000)
    await page.route('**/*', (route) => {
      const r = route.request(),
        url = new URL(r.url())
      if (
        url.origin !== origin ||
        (r.method() !== 'GET' &&
          !/^\/api\/v1\/(auth\/login|projects\/[a-f0-9-]+\/(reports|report-imports(\/preview)?|findings\/[a-f0-9-]+\/(assign|remediation(\/review)?)))$/.test(
            url.pathname,
          ))
      ) {
        blocked++
        return route.abort()
      }
      return route.continue()
    })
    await login(page, role)
    return page
  }
  async function cli(page: Page, args: string[], code = 0) {
    const token = (await page.context().cookies()).find((c) => c.name === 'session')?.value
    if (!token) throw Error('Session unavailable')
    const result = spawnSync(
      process.env.R5_CLI!,
      ['--release', '--port', new URL(upstream).port, 'reports', ...args],
      { encoding: 'utf8', input: token + '\n', timeout: 15000 },
    )
    expect(result.status).toBe(code)
    expect((result.stdout + result.stderr).includes(token)).toBeFalsy()
    return result.stdout
  }
  const head = await session('head')
  expect((await (await head.request.get(api + '/ai/config')).json()).state).toBe('empty')
  const projects = (await (await head.request.get(api + '/projects')).json()).items
  const shared = projects.find((p) => p.name === 'Synthetic shared').id
  const other = projects.find((p) => p.name === 'Synthetic private').id
  await expect(
    head.getByText(/Network testing, scan jobs and external AI are disabled/),
  ).toBeVisible()
  const csrf = (await head.context().cookies()).find((cookie) => cookie.name === 'csrf')
  if (!csrf) throw Error('Missing local CSRF cookie')
  for (const path of [
    '/projects/' + shared + '/scans',
    '/scans/' + randomUUID() + '/cancel',
    '/projects/' + shared + '/scope/validate',
    '/projects/' + shared + '/scope/approve',
    '/ai/config/test',
    '/projects/' + shared + '/findings/' + randomUUID() + '/ai/analyze',
  ]) {
    const denied = await head.request.post(api + path, {
      headers: { 'X-CSRF-Token': csrf.value },
      data: {},
    })
    expect(denied.status()).toBe(403)
    expect((await denied.json()).detail).toMatch(/are disabled$/)
  }
  record('P1 local policy and six disabled actions verified')
  const findings = origin + '/findings?projectId=' + shared
  await head.goto(findings)
  async function upload(rules: string[], version = '1') {
    const fixture = {
      SchemaVersion: 2,
      Results: [
        {
          Type: 'npm',
          Packages: [{ Name: 'demo', Version: version }],
          Vulnerabilities: rules.map((rule) => ({
            VulnerabilityID: rule,
            PkgName: 'demo',
            InstalledVersion: version,
            Severity: 'HIGH',
          })),
        },
      ],
    }
    await head.getByLabel('Local report').setInputFiles({
      name: 'fixture.json',
      mimeType: 'application/json',
      buffer: Buffer.from(JSON.stringify(fixture)),
    })
    await head.getByRole('button', { name: 'Preview report' }).click()
    const [response] = await Promise.all([
      head.waitForResponse(
        (r) => r.url().endsWith('/report-imports') && r.request().method() === 'POST',
      ),
      head.getByRole('button', { name: 'Import report' }).click(),
    ])
    expect(response.status()).toBe(200)
    return (await response.json()).id
  }
  const baseline = await upload(['STAYS', 'OMITTED'])
  await head.getByRole('link', { name: /^STAYS ·/ }).click()
  const detail = head.url()
  await head.getByLabel('Task owner').selectOption({ label: 'Fixture developer' })
  await head.getByLabel('Due date (UTC)').fill('2020-01-01')
  await head.getByLabel('Assignment rationale').fill('Review synthetic issue')
  await head.getByRole('button', { name: 'Assign task' }).click()
  await expect(head.getByText(/Overdue/)).toBeVisible()
  const dev = await session('developer')
  await dev.goto(detail)
  await dev.getByLabel(/Progress .*submits/).fill('100')
  await dev.getByRole('button', { name: 'Save progress' }).click()
  await expect(dev.getByText(/awaiting review · 100%/)).toBeVisible()
  record('PASS import assignment and developer completion')
  await head.goto(findings)
  const followup = await upload(['STAYS', 'NEW'])
  await head.getByRole('link', { name: 'Compare batches' }).click()
  await head.getByLabel('Baseline').selectOption(baseline)
  await head.getByLabel('Follow-up').selectOption(followup)
  await expect(head.getByText(/new 1 · persistent 1 · candidate resolved 1/)).toBeVisible()
  const base = api + '/projects/' + shared
  async function read(path: string) {
    const result = await head.request.get(base + path)
    expect(result.status()).toBe(200)
    return result.json()
  }
  const comparison = '/retest?baseline=' + baseline + '&followup=' + followup
  const diff = await read(comparison)
  expect(diff.coverage).toBe('unavailable')
  expect(diff.counts).toEqual({
    new: 1,
    persistent: 1,
    candidate_resolved: 1,
    regressed: 0,
    unverified: 0,
  })
  await expect(head.getByText(/Independent fix review required/)).toBeVisible()
  await expect(head.getByRole('button', { name: 'Confirm reviewed fix' })).toBeVisible()
  const issue = (outcome: string) =>
    '/findings/' + diff.records.find((r) => r.outcome === outcome).baseline_findings[0]
  const omitted = issue('candidate_resolved')
  const assigned = issue('persistent')
  const original = await read(omitted)
  expect(original).toMatchObject({ status: 'open', status_revision: 0 })
  expect(await read(omitted + '/history')).toEqual([])
  record('PASS compatible comparison unavailable coverage omission open pending review')
  await head.getByRole('link', { name: 'Project reports' }).click()
  await expect(head.getByText(/awaiting review · 100% · Overdue/)).toBeVisible()
  await head.getByLabel('Report type').selectOption('technical')
  // Lose the first acknowledgement after the real API committed the snapshot.
  let firstId = ''
  await head.route(api + '/projects/' + shared + '/reports', async (route) => {
    if (route.request().method() !== 'POST' || firstId) return route.fallback()
    const response = await route.fetch({ maxRedirects: 0 })
    expect(response.status()).toBe(202)
    const first = await response.json()
    expect(first.status).toBe('queued')
    firstId = first.id
    await route.abort()
  })
  await head.getByRole('button', { name: 'Generate report' }).click()
  const [submitted] = await Promise.all([
    head.waitForResponse((r) => r.url().endsWith('/reports') && r.request().method() === 'POST'),
    head.getByRole('button', { name: 'Retry request' }).click(),
  ])
  expect(submitted.status()).toBe(202)
  const job = await submitted.json()
  expect(job.id).toBe(firstId)
  await expect(head.getByText('ready · 100%', { exact: true })).toBeVisible({
    timeout: 30000,
  })
  const listed = JSON.parse(await cli(head, ['list', shared]))
  expect(listed).toHaveLength(1)
  const [row] = listed
  expect(row).toMatchObject({
    id: job.id,
    project_id: shared,
    type: 'technical',
    status: 'ready',
    progress: 100,
  })
  record('PASS comparison lost acknowledgement retry one report and CLI list')
  for (const fmt of ['pdf', 'json']) {
    const link = head.getByRole('link', {
      name: 'Download ' + fmt.toUpperCase() + ' for ' + row.id,
    })
    await expect(link).toHaveAttribute(
      'href',
      '/api/v1/projects/' + shared + '/reports/' + row.id + '/download?format=' + fmt,
    )
    const [download] = await Promise.all([head.waitForEvent('download'), link.click()])
    const bytes = readFileSync(await download.path())
    const output = 'cli.' + fmt
    await cli(head, ['export', shared, row.id, '--format', fmt, '--output', output])
    expect(statSync(output).mode & 0o777).toBe(0o600)
    expect(bytes.equals(readFileSync(output))).toBe(true)
    if (fmt === 'json') {
      const doc = JSON.parse(bytes.toString())
      expect(doc.project).toBe(shared)
      expect(doc.groups).toHaveLength(3)
      expect(doc.coverage).toBe('Unavailable')
    } else expect(bytes.subarray(0, 5).toString()).toBe('%PDF-')
  }
  record('PASS AI off PDF and JSON private CLI browser byte equality')
  const privateBase = api + '/projects/' + other + '/reports'
  const privateJob = await head.request.post(privateBase, {
    headers: {
      'X-CSRF-Token': (await head.context().cookies()).find((c) => c.name === 'csrf')!.value,
    },
    data: { request_key: randomUUID(), type: 'executive' },
  })
  expect(privateJob.status()).toBe(202)
  const id = (await privateJob.json()).id
  await expect
    .poll(async () => (await (await head.request.get(privateBase + '/' + id)).json()).status, {
      timeout: 20000,
    })
    .toBe('ready')
  expect((await dev.request.get(privateBase)).status()).toBe(403)
  expect((await dev.request.get(privateBase + '/' + id + '/download?format=pdf')).status()).toBe(
    403,
  )
  expect(
    (
      await dev.request.get(
        api + '/projects/' + shared + '/reports/' + id + '/download?format=json',
      )
    ).status(),
  ).toBe(404)
  await cli(dev, ['export', other, id, '-o', 'denied.pdf'], 3)
  expect(existsSync('denied.pdf')).toBe(false)
  await head.goto(origin + '/dashboard')
  await head.getByLabel('Evidence project').selectOption(shared)
  await expect(
    head.getByText(/2 batches · 1 ready reports · 1 awaiting review · 1 overdue tasks/),
  ).toBeVisible()
  await head.getByRole('link', { name: 'Reports and remediation' }).click()
  await expect(head.getByText('ready · 100%', { exact: true })).toBeVisible()
  record('PASS project denial 403 404 and dashboard totals')

  await head.goto(detail)
  const [approval] = await Promise.all([
    head.waitForResponse((r) => r.url() === base + assigned + '/remediation/review'),
    head.getByRole('button', { name: 'Approve task' }).click(),
  ])
  expect(approval.status()).toBe(200)
  const approved = await approval.json()
  expect(approved).toMatchObject({
    status: 'approved',
    progress: 100,
    revision: 3,
  })
  const stale = await head.request.post(approval.url(), {
    headers: { 'X-CSRF-Token': csrf.value },
    data: {
      expected_revision: approved.revision - 1,
      decision: 'changes_requested',
    },
  })
  expect(stale.status()).toBe(409)
  expect((await stale.json()).detail).toContain('Task changed')
  await head.reload()
  await expect(head.getByText(/approved · 100%/)).toBeVisible()
  expect((await read(assigned)).status).toBe('open')
  record('PASS reviewed remediation stale edit 409 and separate open finding')

  await head.goto(findings)
  const older = await upload(['VERSIONED'], '2')
  const newer = await upload(['VERSIONED'], '3')
  await head.getByRole('link', { name: 'Compare batches' }).click()
  await head.getByLabel('Baseline').selectOption(older)
  await head.getByLabel('Follow-up').selectOption(newer)
  await expect(head.getByText(/candidate resolved 0 · regressed 0 · unverified 2/)).toBeVisible()
  await expect(head.getByText(/version not inventoried in both batches/)).toHaveCount(2)
  await expect(head.getByRole('button', { name: 'Confirm reviewed fix' })).toHaveCount(0)
  record('PASS incompatible versions two unverified with reasons and no fix')

  const downloadBase = base + '/reports/' + row.id + '/download?format='
  const allowed = await dev.request.get(downloadBase + 'pdf')
  expect(allowed.status()).toBe(200)
  // The evidence middleware sets the final response policy for all private evidence.
  expect(allowed.headers()['cache-control']).toBe('no-store')
  expect(allowed.headers()['x-content-type-options']).toBe('nosniff')
  expect(allowed.headers()['content-disposition']).toBe('attachment; filename="' + row.id + '.pdf"')
  expect((await allowed.body()).equals(readFileSync('cli.pdf'))).toBe(true)
  await cli(dev, ['export', shared, row.id, '-o', 'member.pdf'])
  expect(readFileSync('member.pdf').equals(readFileSync('cli.pdf'))).toBe(true)
  writeFileSync('restart', '')
  await expect.poll(() => existsSync('ready'), { timeout: 35000 }).toBe(true)
  expect((await dev.request.get(api + '/auth/me')).status()).toBe(200)
  await head.goto(origin + '/reports?projectId=' + shared)
  for (const fmt of ['pdf', 'json']) {
    const link = head.getByRole('link', {
      name: 'Download ' + fmt.toUpperCase() + ' for ' + row.id,
    })
    const [download] = await Promise.all([head.waitForEvent('download'), link.click()])
    const bytes = readFileSync(await download.path())
    const output = 'restart.' + fmt
    await cli(head, ['export', shared, row.id, '--format', fmt, '-o', output])
    expect(statSync(output).mode & 0o777).toBe(0o600)
    expect(bytes.equals(readFileSync(output)) && bytes.equals(readFileSync('cli.' + fmt))).toBe(
      true,
    )
    expect((await dev.request.get(downloadBase + fmt)).status()).toBe(403)
    const denied = 'revoked.' + fmt
    await cli(dev, ['export', shared, row.id, '--format', fmt, '-o', denied], 3)
    expect(existsSync(denied)).toBe(false)
  }
  record('PASS restart unchanged private PDF JSON bytes and revoked member denial')
  expect(
    (await head.request.get(base + '/evidence/' + original.observation.evidence_ref)).status(),
  ).toBe(410)
  expect(await read(omitted)).toMatchObject({
    status: 'open',
    status_revision: 0,
    observation: { retention_status: 'expired', evidence: {} },
  })
  expect(await read(omitted + '/history')).toEqual([])
  const expired = await read(comparison)
  expect(expired.counts).toEqual({
    new: 0,
    persistent: 0,
    candidate_resolved: 0,
    regressed: 0,
    unverified: 4,
  })
  await head.goto(detail)
  await expect(head.getByText('Evidence expired', { exact: true })).toBeVisible()
  expect(blocked).toBe(0)
  record('PASS expired evidence 410 four unverified and omitted finding still open')
  writeFileSync('complete', 'ok')
}
