// Private stdin and stdout pipes only. The driver retains hashes and synthetic IDs.
import { chromium, expect } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { createHash, randomUUID } from 'node:crypto'
import { mkdtempSync, readFileSync, rmSync, statSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const input = JSON.parse(readFileSync(0, 'utf8'))
const origin = 'http://127.0.0.1:' + input.port
const api = origin + '/api/v1'
const work = mkdtempSync(join(tmpdir(), 'aegis-vm-'))
let browser
let step = 'browser'
try {
  browser = await chromium.launch()
  const page = await browser.newPage({ serviceWorkers: 'block' })
  page.setDefaultTimeout(15000)
  let external = 0
  await page.route('**/*', (route) => {
    if (new URL(route.request().url()).origin !== origin) {
      external++
      return route.abort()
    }
    return route.continue()
  })
  step = 'login'
  await page.goto(origin + '/login')
  await page.locator('#login-email').fill(input.email)
  await page.locator('#login-password').fill(input.password)
  await page.getByRole('button', { name: 'Sign In' }).click()
  await expect(page).toHaveURL(origin + '/dashboard')
  const cookies = await page.context().cookies()
  const session = cookies.find((c) => c.name === 'session').value
  const headers = { 'X-CSRF-Token': cookies.find((c) => c.name === 'csrf').value }
  async function request(path, data, status = 200) {
    const response = await page.request.fetch(api + path, {
      headers,
      method: data ? 'POST' : 'GET',
      data,
      maxRedirects: 0,
      timeout: 10000,
    })
    expect(response.status()).toBe(status)
    return response.json()
  }
  const me = await request('/auth/me')
  expect(me.role).toBe('head')
  const saved = input.saved
  step = 'project'
  const project =
    saved?.project ??
    (
      await request(
        '/projects',
        { name: 'Synthetic L6', url: 'https://offline.invalid', environment: 'staging' },
        201,
      )
    ).id
  const path = '/projects/' + project
  expect((await request(path)).owner_id).toBe(me.id)
  step = 'import'
  const batch = saved
    ? await request(path + '/report-imports/' + saved.batch)
    : await request(path + '/report-imports', [
        {
          RuleID: 'fixture-secret',
          File: 'src/config.py',
          StartLine: 12,
          Commit: 'a'.repeat(40),
          Secret: 'REDACTED',
          Match: 'REDACTED',
        },
      ])
  expect(batch.synthetic).toBe(true)
  expect(batch.observations).toHaveLength(1)
  const finding = batch.observations[0].finding_id
  expect((await request(path + '/findings')).map((f) => f.id)).toEqual([finding])
  let audit
  if (input.triage) {
    step = 'triage'
    const resource = path + '/findings/' + finding
    if (!saved) {
      const change = await page.request.patch(api + resource + '/status', {
        headers,
        maxRedirects: 0,
        data: {
          batch_id: batch.id,
          reviewed: true,
          expected_revision: 0,
          rationale: 'temporary_exception',
          status: 'accepted_risk',
          expires_at: new Date(Date.now() + 3600000).toISOString(),
        },
      })
      expect(change.status()).toBe(200)
    }
    expect((await request(resource)).status).toBe('accepted_risk')
    const events = await request(resource + '/history')
    expect(events).toHaveLength(1)
    expect(events[0]).toMatchObject({
      batch_id: batch.id,
      actor_id: me.id,
      reviewed: true,
      from_status: 'open',
      to_status: 'accepted_risk',
      revision: 1,
    })
    audit = events[0].audit_id
    expect(audit).toBeTruthy()
  }
  step = 'generation'
  const report =
    saved?.report ??
    (await request(path + '/reports', { type: 'technical', request_key: randomUUID() }, 202)).id
  await expect
    .poll(async () => (await request(path + '/reports/' + report)).status, { timeout: 60000 })
    .toBe('ready')
  const proof = { head: me.id, project, batch: batch.id, finding, report }
  if (audit) proof.audit = audit
  step = 'downloads'
  await page.goto(origin + '/reports?projectId=' + project)
  for (const format of ['pdf', 'json']) {
    const link = page.getByRole('link', {
      name: 'Download ' + format.toUpperCase() + ' for ' + report,
    })
    await expect(link).toHaveAttribute(
      'href',
      '/api/v1' + path + '/reports/' + report + '/download?format=' + format,
    )
    const [download] = await Promise.all([page.waitForEvent('download'), link.click()])
    const bytes = readFileSync(await download.path())
    const output = join(work, 'cli.' + format)
    execFileSync(
      input.cli,
      [
        '--release',
        '--port',
        String(input.port),
        'reports',
        'export',
        project,
        report,
        '--format',
        format,
        '--output',
        output,
      ],
      { input: session + '\n', stdio: 'pipe', timeout: 20000 },
    )
    expect(statSync(output).mode & 0o777).toBe(0o600)
    expect(bytes.equals(readFileSync(output))).toBe(true)
    if (format === 'json') {
      const doc = JSON.parse(bytes)
      expect(doc.synthetic).toBe(true)
      expect(doc.groups).toHaveLength(1)
      expect(doc.project).toBe(project)
    } else expect(bytes.subarray(0, 5).toString()).toBe('%PDF-')
    proof[format] = createHash('sha256').update(bytes).digest('hex')
  }
  if (saved) expect(proof).toEqual(saved)
  expect(external).toBe(0)
  if (!input.stage) {
    await page.getByRole('button', { name: 'User menu' }).click()
    await page.getByRole('menuitem', { name: 'Sign out' }).click()
    await expect(page).toHaveURL(origin + '/login')
  }
  if (process.stdout.isTTY) throw Error()
  process.stdout.write(
    JSON.stringify({
      proof,
      browser: browser.version(),
      session: input.stage ? session : undefined,
    }),
  )
} catch {
  process.stderr.write('Failed VM check ' + step + '\n')
  process.exitCode = 1
} finally {
  await browser?.close()
  rmSync(work, { recursive: true, force: true })
}
