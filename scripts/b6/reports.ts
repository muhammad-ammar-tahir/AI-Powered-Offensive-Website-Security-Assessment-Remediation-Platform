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
          !/^\/api\/v1\/(auth\/login|projects\/[a-f0-9-]+\/(reports|report-imports(\/preview)?|findings\/[a-f0-9-]+\/(assign|remediation)))$/.test(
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
  async function upload(rules: string[]) {
    const fixture = {
      SchemaVersion: 2,
      Results: [
        {
          Type: 'npm',
          Packages: [{ Name: 'demo', Version: '1' }],
          Vulnerabilities: rules.map((rule) => ({
            VulnerabilityID: rule,
            PkgName: 'demo',
            InstalledVersion: '1',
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
  expect(blocked).toBe(0)
  record('PASS project denial 403 404 and dashboard totals')
  writeFileSync('complete', 'ok')
}
