// Disposable local release only. No target, launch request or privileged profile.
import { execFileSync } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { createServer } from 'node:net'
import { fileURLToPath } from 'node:url'
import { chromium, expect } from '@playwright/test'

const root = fileURLToPath(new URL('../../', import.meta.url))
const secret = () => randomBytes(32).toString('hex')
const project = 'l2_' + secret().slice(0, 16)
const socket = createServer()
await new Promise((resolve) => socket.listen(0, '127.0.0.1', resolve))
const port = socket.address().port
await new Promise((resolve) => socket.close(resolve))
const origin = 'http://127.0.0.1:' + port
const password = secret()
const devPassword = secret()
const env = { PATH: process.env.PATH, HOME: process.env.HOME, AEGIS_PORT: String(port) }
for (const key of ['DB_ADMIN', 'DB_PASSWORD', 'REDIS_PASSWORD', 'APP_KEY', 'SERVICE_KEY'])
  env['AEGIS_' + key] = secret()
const files = ['-f', 'compose.release.yaml']
if (process.argv.includes('--cached')) files.push('-f', 'scripts/release-cached.yaml')
const compose = (args, input) =>
  execFileSync(
    'docker',
    [
      '--host',
      'unix:///var/run/docker.sock',
      'compose',
      '--env-file',
      '/dev/null',
      '-p',
      project,
      ...files,
      ...args,
    ],
    {
      cwd: root, env, input, stdio: 'pipe', encoding: 'utf8', timeout: 1200000,
      // Keep the complete dump check bounded even with 2,000 extra observations.
      maxBuffer: args.includes('pg_dump') && process.argv.includes('--measure-findings')
        ? 8 * 1024 * 1024 : 1024 * 1024,
    },
  )
const python = (input) => compose(['exec', '-T', 'backend', 'python', '-'], input).trim()
let stage = 'manifest'
console.log('Disposable release', project)
let browser
let started = false
try {
  const { services, networks, volumes } = JSON.parse(compose(['config', '--format', 'json']))
  expect(Object.keys(services).sort()).toEqual(['backend', 'postgres', 'redis'])
  expect(networks.data.internal).toBe(true)
  if (process.argv.includes('--cached')) {
    for (const name of ['postgres', 'backend']) {
      expect(services[name].build.network).toBe('none')
      expect(services[name].build.additional_contexts.packages).toBe(root + 'packages')
    }
  }
  for (const volume of Object.values(volumes)) {
    expect(volume.name.startsWith(project + '_')).toBe(true)
    expect(volume.external).toBeFalsy()
  }
  for (const [name, service] of Object.entries(services)) {
    expect(['postgres', 'redis', '10001:10001']).toContain(service.user)
    expect(service.privileged).toBeFalsy()
    expect(service.cap_drop).toEqual(['ALL'])
    expect(service.security_opt).toEqual(['no-new-privileges:true'])
    for (const field of ['cap_add', 'devices', 'network_mode', 'pid', 'ipc', 'use_api_socket'])
      expect(service[field]).toBeFalsy()
    expect((service.volumes ?? []).every((v) => v.type === 'volume')).toBe(true)
    if (name !== 'backend') expect(service.ports ?? []).toEqual([])
  }
  expect(services.backend.ports).toEqual([
    expect.objectContaining({
      host_ip: '127.0.0.1',
      published: String(port),
      target: 8765,
    }),
  ])
  console.log('Disposable project', project, 'loopback port', port)
  stage = 'startup'
  started = true
  compose(['up', '-d', '--build', '--wait', '--wait-timeout', '120'])
  for (const service of Object.keys(services)) {
    expect(compose(['exec', '-T', service, 'id', '-u']).trim()).toMatch(/^[1-9]\d*$/)
  }
  stage = 'fixture'
  // Only this disposable database needs synthetic accounts and a historical socket row.
  const fixtureSql = (sql) =>
    compose(
      [
        'exec',
        '-T',
        'postgres',
        'psql',
        '-qAt',
        '-X',
        '-v',
        'ON_ERROR_STOP=1',
        '-U',
        'postgres',
        '-d',
        'aegis',
      ],
      sql,
    )
  expect(fixtureSql('SELECT count(*) FROM users;').trim()).toBe('0')
  const credentials = python(`
from pathlib import Path
import os
from urllib.parse import urlsplit
from psycopg.sql import Literal
from app.core.security import password_hash
assert not Path("scripts/seed_dev.py").exists()
assert not list(Path(".").glob(".env*"))
for file in Path("dashboard").rglob("*"):
    if file.is_file():
        assert not file.name.startswith(".")
        for k in ("APP_SECRET_KEY", "SERVICE_AUTH_SECRET", "DATABASE_URL", "REDIS_URL"):
            assert os.environ[k].encode() not in file.read_bytes()
        for k in ("DATABASE_URL", "REDIS_URL"):
            assert urlsplit(os.environ[k]).password.encode() not in file.read_bytes()
for value in ("${password}", "${devPassword}"):
    print(Literal(password_hash(value)).as_string())
`).split('\n')
  const job = fixtureSql(`
    BEGIN;
    SET LOCAL ROLE aegis_owner;
    INSERT INTO users (id, name, email, role, password_hash, is_active) VALUES
      (gen_random_uuid(), 'Local', 'local@example.invalid', 'head', ${credentials[0]}, true),
      (gen_random_uuid(), 'Developer', 'dev@example.invalid', 'developer', ${credentials[1]}, true);
    INSERT INTO projects (id, name, url, environment, status, owner_id)
      SELECT gen_random_uuid(), 'Synthetic release fixture', 'https://release.invalid',
             'staging', 'active', id FROM users WHERE email='local@example.invalid';
    INSERT INTO project_members (id, project_id, user_id, role)
      SELECT gen_random_uuid(), p.id, u.id, 'developer' FROM projects p, users u
      WHERE u.email='dev@example.invalid';
    INSERT INTO scan_jobs (id, project_id, created_by, depth, profile, execution_mode,
                           status, progress, stage, result_summary)
      SELECT gen_random_uuid(), id, owner_id, 'blackbox', 'passive', 'simulation',
             'completed', 100, 'completed',
             '{"execution_path":"local_fixture","is_security_assessment":false}'::jsonb
      FROM projects RETURNING id;
    COMMIT;
  `).trim()
  expect(job).toMatch(/^[0-9a-f-]{36}$/)
  browser = await chromium.launch()
  const page = await browser.newPage({ serviceWorkers: 'block' })
  page.setDefaultTimeout(15000)
  const external = []
  await page.route('**/*', (route) => {
    if (new URL(route.request().url()).origin !== origin) {
      external.push(true)
      return route.abort()
    }
    return route.continue()
  })
  const api = origin + '/api/v1'
  const path = origin + '/scans/' + job
  stage = 'JSON routing'
  for (const url of [api + '/missing', origin + '/assets/missing.js', origin + '/.env']) {
    const response = await page.request.get(url)
    expect(response.status()).toBe(404)
    expect(response.headers()['content-type']).toContain('application/json')
  }
  stage = 'login'
  await page.goto(origin + '/login')
  await page.locator('#login-email').fill('local@example.invalid')
  await page.locator('#login-password').fill(password)
  await page.getByRole('button', { name: 'Sign In' }).click()
  await expect(page).toHaveURL(origin + '/dashboard')
  expect((await page.request.get(api + '/auth/me')).status()).toBe(200)
  const cookies = await page.context().cookies()
  expect(cookies.some((c) => c.name === 'session' && c.secure && c.httpOnly)).toBe(true)
  expect(cookies.some((c) => c.name === 'csrf' && c.secure && !c.httpOnly)).toBe(true)
  await page.evaluate(() => document.fonts.ready)
  expect(await page.evaluate(() => document.fonts.check('14px "Inter Variable"'))).toBe(true)
  const storage = await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))
  for (const value of [password, ...cookies.map((c) => c.value)])
    expect(storage.includes(value)).toBe(false)
  stage = 'CSRF'
  expect((await page.request.post(api + '/auth/logout')).status()).toBe(403)
  console.log('PASS non-root core, assets, JSON, login, secure cookies, CSRF denial')
  stage = 'offline project registration'
  await page.goto(origin + '/dashboard')
  await page.getByRole('link', { name: 'Register Project' }).click()
  await expect(page).toHaveURL(origin + '/projects/new/details')
  const ownerField = page.getByLabel('Owner', { exact: true })
  await expect(ownerField).toHaveValue('Local')
  await expect(ownerField).not.toBeEditable()
  await expect(page.getByRole('button', { name: /Validate DNS/i })).toHaveCount(0)
  await page.getByLabel('Project Name').fill('Synthetic offline review')
  await page.getByLabel('Target URL').fill('https://review.invalid')
  const hasDraft = () =>
    page.evaluate(() => JSON.stringify(sessionStorage).includes('Synthetic offline review'))
  await expect.poll(hasDraft).toBe(true)
  const [registration] = await Promise.all([
    page.waitForResponse((r) => r.url() === api + '/projects' && r.request().method() === 'POST'),
    page.getByRole('button', { name: 'Create project', exact: true }).click(),
  ])
  expect(registration.status()).toBe(201)
  expect(registration.request().postDataJSON()).not.toHaveProperty('owner_id')
  const registered = await registration.json()
  expect(registered.id).toMatch(/^[0-9a-f-]{36}$/)
  const owner = await (await page.request.get(api + '/auth/me')).json()
  expect(registered.owner_id).toBe(owner.id)
  const registeredApi = api + '/projects/' + registered.id
  await expect(page).toHaveURL(origin + '/findings?projectId=' + registered.id)
  await expect(page.getByRole('combobox', { name: 'Project', exact: true })).toHaveValue(
    registered.id,
  )
  await expect.poll(hasDraft).toBe(false)
  console.log('PASS offline registration, signed-in owner, draft cleanup and findings selection')
  await page.reload()
  await expect(page.getByRole('combobox', { name: 'Project', exact: true })).toHaveValue(registered.id)
  await expect.poll(hasDraft).toBe(false)
  expect((await (await page.request.get(registeredApi)).json()).owner_id).toBe(owner.id)
  console.log('PASS N10 dashboard registration, API owner and draft removal after reload')
  if (process.argv.includes('--measure-findings')) {
    stage = 'N11 generated finding pages'
    const headers = {
      'Content-Type': 'application/jsonl',
      'X-CSRF-Token': cookies.find((c) => c.name === 'csrf').value,
    }
    let count = 0
    for (const size of [20, 250, 2000]) {
      while (count < size) {
        const lines = Array.from({ length: Math.min(size - count, 64) }, () =>
          JSON.stringify({
            'template-id': 'fixture-' + String(count++).padStart(4, '0'),
            'matched-at': 'https://review.invalid/login',
            info: { severity: 'high' },
          }),
        )
        const saved = await page.request.post(registeredApi + '/report-imports', {
          headers, data: lines.join('\n'),
        })
        expect(saved.status()).toBe(200)
        expect((await saved.json()).observations).toHaveLength(lines.length)
      }
      for (let sample = 1; sample <= 3; sample++) {
        // Reload clears the query cache. Include only findings and group response bodies.
        await page.reload()
        const metrics = await page.evaluate(async ({ base, size }) => {
          const start = performance.now()
          while (performance.now() - start < 60000) {
            if (document.body.innerText.includes(size + ' of ' + size + ' findings') &&
                document.querySelectorAll('a[href^="/findings/"]').length >= 10) {
              const entries = performance.getEntriesByType('resource').filter(
                (r) => r.name.startsWith(base + '/findings?') || r.name.startsWith(base + '/finding-groups?'),
              )
              return {
                requests: entries.length,
                bytes: entries.reduce((sum, r) => sum + r.decodedBodySize, 0),
                ms: Math.round(performance.now() - Math.min(...entries.map((r) => r.startTime))),
              }
            }
            await new Promise(requestAnimationFrame)
          }
          throw Error('Findings page unavailable')
        }, { base: registeredApi, size })
        expect(metrics.bytes).toBeGreaterThan(0)
        console.log('N11', size, sample, metrics.requests, metrics.bytes, metrics.ms)
      }
    }
    stage = 'N11 last page and empty search'
    const last = await page.request.get(registeredApi + '/findings?offset=1999&limit=1')
    expect(last.status()).toBe(200)
    const [tail] = await last.json()
    const search = page.getByLabel('Search findings')
    await search.fill(tail.id)
    await expect(page.getByText('1 of 2000 findings', { exact: true })).toBeVisible()
    await expect(page.getByRole('link', { name: new RegExp(tail.id) })).toBeVisible()
    await search.fill('no-such-fixture')
    await expect(page.getByText('0 of 2000 findings', { exact: true })).toBeVisible()
    await expect(page.locator('a[href^="/findings/"]')).toHaveCount(0)
    console.log('PASS N11 last-page match and empty search')
  }
  stage = 'source preview redaction'
  const projectId = (await (await page.request.get(api + '/scans/' + job)).json()).job.project_id
  const marker = secret()
  const imports = api + '/projects/' + projectId + '/report-imports'
  const fixture = {
    headers: { 'X-CSRF-Token': cookies.find((c) => c.name === 'csrf').value },
    data: [
      {
        RuleID: 'fixture-secret',
        File: 'src/config.py',
        StartLine: 12,
        Commit: 'a'.repeat(40),
        Secret: 'REDACTED',
        Match: 'REDACTED',
        Message: marker,
      },
    ],
  }
  const preview = await page.request.post(imports + '/preview', fixture)
  expect(preview.status()).toBe(200)
  expect((await preview.text()).includes(marker)).toBe(false)
  expect((await preview.json()).observations[0].tool).toBe('gitleaks')
  stage = 'stored source finding'
  const storedBatch = await page.request.post(imports, fixture)
  expect(storedBatch.status()).toBe(200)
  expect((await storedBatch.text()).includes(marker)).toBe(false)
  const saved = await storedBatch.json()
  expect(saved.source_sha256).toBe((await preview.json()).source_sha256)
  expect(saved.synthetic).toBe(true)
  const findingId = saved.observations[0].finding_id
  const projectFindings = api + '/projects/' + projectId + '/findings'
  const findings = await (await page.request.get(projectFindings)).json()
  expect(findings.map((item) => item.id)).toEqual([findingId])
  stage = 'finding review'
  const reviewedPath = projectFindings + '/' + findingId
  const decision = await page.request.patch(reviewedPath + '/status', {
    headers: fixture.headers,
    data: {
      status: 'fixed',
      batch_id: saved.id,
      expected_revision: 0,
      reviewed: true,
      rationale: 'remediation_verified',
    },
  })
  expect(decision.status()).toBe(200)
  const fixed = await decision.json()
  expect(fixed.affected_version).toBe('a'.repeat(40))
  for (const [route, title] of [
    ['findings', 'Imported findings'],
    ['reports', 'Generate private report'],
  ]) {
    await page.goto(origin + '/' + route + '?projectId=' + projectId)
    await expect(page.getByText(title, { exact: true })).toBeVisible()
    expect((await page.content()).includes(marker)).toBe(false)
    const stored = await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))
    expect(stored.includes(marker)).toBe(false)
  }
  expect(compose(['logs', '--no-color', 'backend']).includes(marker)).toBe(false)
  console.log('PASS source preview, findings and reports screens, browser storage')
  stage = 'synthetic project'
  await page.goto(origin + '/findings?projectId=' + projectId)
  await expect(page.getByText('1 of 1 findings')).toBeVisible()
  const upload = page.getByLabel('Local report')
  const choose = async (data) =>
    upload.setInputFiles({
      name: 'synthetic.json',
      mimeType: 'application/json',
      buffer: Buffer.from(data),
    })
  stage = 'N13 preview limits'
  const batchCount = async () => {
    const response = await page.request.get(imports)
    expect(response.status()).toBe(200)
    return (await response.json()).length
  }
  const beforePreview = await batchCount()
  const previewButton = page.getByRole('button', { name: 'Preview report' })
  const saveButton = page.getByRole('button', { name: 'Import report' })
  await expect(page.getByText(/single-site ZAP/)).toBeVisible()
  await choose(' '.repeat(65537))
  await previewButton.click()
  await expect(page.getByRole('alert')).toContainText('65,536')
  await expect(saveButton).toHaveCount(0)
  const row = { rule: 'missing_label', component: 'api', severity: 'low' }
  await choose(JSON.stringify({ version: 1, observations: [row, row] }).padEnd(65536))
  await previewButton.click()
  await expect(page.getByText(/1 duplicate record merged or ignored/)).toBeVisible()
  await page.getByRole('button', { name: 'Discard preview' }).click()
  await expect(saveButton).toHaveCount(0)
  stage = 'N13 partial preview'
  const format = page.getByLabel('Report format')
  await format.selectOption('application/jsonl')
  const line = JSON.stringify({
    'template-id': 'fixture-review',
    type: 'http',
    info: { severity: 'Medium' },
    'matched-at': 'https://demo.invalid/api/users/42',
  })
  await choose([line, line, '{'].join('\n'))
  await previewButton.click()
  await expect(page.getByText(/Partial import/)).toBeVisible()
  await expect(page.getByText('Rejected lines: 3')).toBeVisible()
  await format.selectOption('application/json')
  await expect(saveButton).toHaveCount(0)
  stage = 'N13 malformed preview'
  await choose('{')
  await page.getByRole('button', { name: 'Preview report' }).click()
  await expect(page.getByText(/Preview failed/)).toBeVisible()
  await expect(page.getByRole('alert')).toContainText('JSON syntax')
  await expect(saveButton).toHaveCount(0)
  expect(await batchCount()).toBe(beforePreview)
  stage = 'preview warning'
  await choose(JSON.stringify([{ RuleID: 'fixture-secret', File: 'src/config.py' }]))
  await page.getByRole('button', { name: 'Preview report' }).click()
  await expect(page.getByText(/source revision unavailable/)).toBeVisible()
  expect(await (await page.request.get(projectFindings)).json()).toHaveLength(1)
  stage = 'related import'
  await choose(JSON.stringify([{ ...fixture.data[0], PreviousFile: 'src/old.py' }]))
  await page.getByRole('button', { name: 'Preview report' }).click()
  await expect(page.getByText(/Preview · gitleaks_json/)).toBeVisible()
  await page.getByRole('button', { name: 'Import report' }).click()
  await expect(page.getByText('2 of 2 findings')).toBeVisible()
  stage = 'N13 replay'
  const expiry = /Evidence expiry (\d{4}-\d{2}-\d{2}) UTC/
  const firstExpiry = (await page.getByText(expiry).innerText()).match(expiry)[1]
  await previewButton.click()
  await expect(page.getByText(/Already imported in this project/)).toBeVisible()
  await saveButton.click()
  await expect(page.getByText(/Already imported. No new records/)).toContainText(firstExpiry)
  expect(await batchCount()).toBe(beforePreview + 1)
  expect((await (await page.request.get(projectFindings)).json())).toHaveLength(2)
  console.log('PASS N13 limits, discard, partial, malformed, replay and expiry')
  stage = 'reviewed group'
  await page.getByLabel('Status', { exact: true }).selectOption('fixed')
  await expect(page.getByText('1 of 2 findings')).toBeVisible()
  await page.getByText('Review group · 2 source records').click()
  await expect(page.locator('details[open] a')).toHaveCount(2)
  await expect(page.getByText(/Same tool, rule/)).toBeVisible()
  await page.getByRole('link', { name: new RegExp(findingId) }).click()
  stage = 'redacted detail'
  await expect(page.locator('pre')).toContainText('fixture-secret')
  await page.reload()
  await expect(page.getByText('open → fixed · remediation_verified')).toBeVisible()
  await expect(page.locator('pre')).toContainText('fixture-secret')
  expect((await page.content()).includes(marker)).toBe(false)
  if (process.argv.includes('--cached')) {
    stage = 'disabled guidance'
    const findingUrl = page.url()
    const config = api + '/ai/config'
    await expect(page.getByText(/AI disabled or unconfigured/)).toBeVisible()
    await expect(page.getByRole('button', { name: 'Preview AI input' })).toBeDisabled()
    stage = 'disconnected AI settings'
    await page.route(config, (r) => r.abort())
    await page.goto(origin + '/ai-settings')
    await expect(page.getByText('AI settings unavailable', { exact: true })).toBeVisible()
    await page.unroute(config)
    await page.reload()
    stage = 'head configures local fixture'
    await page.getByText('Local Ollama', { exact: true }).click()
    await page.locator('#ai-enabled-toggle').click()
    await page.getByRole('button', { name: 'Save Configuration' }).click()
    await expect(page.getByText('Configuration enabled')).toBeVisible()
    // A disposable, loopback-only Ollama stub inside the test container.
    compose([
      'exec',
      '-d',
      '-T',
      'backend',
      'python',
      '-c',
      `
from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
import json
class Fixture(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_POST(self):
        assert self.path=="/api/chat" and "Authorization" not in self.headers
        body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert body["model"]=="fixture" and "tools" not in body
        messages=body["messages"]
        if len(messages)==1:
            assert messages[0]["content"]=="Reply with OK."
            text="OK"
        else:
            assert [m["role"] for m in messages]==["system","user"]
            summary=json.loads(messages[1]["content"])
            assert summary["synthetic"] and summary["evidence"]=="E1"
            assert "fixture-secret" not in messages[1]["content"]
            if not Path("/tmp/fixture-attempt").exists():
                Path("/tmp/fixture-attempt").touch()
                self.send_error(429)
                return
            text=json.dumps(dict(summary="The available observation is insufficient to establish impact.",
                evidence_ids=["E1"],uncertainty="unknown",
                remediation=[dict(priority="high",action="Document any remaining gaps in coverage.")],
                verification_steps=["Check unaffected behavior with a negative control."]))
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.end_headers()
        self.wfile.write(json.dumps(dict(done=True,message=dict(content=text))).encode())
server=HTTPServer(("127.0.0.1",11434),Fixture)
Path("/tmp/mock-ready").touch()
server.serve_forever()
`,
    ])
    python(`from pathlib import Path
import time
for _ in range(50):
    if Path("/tmp/mock-ready").exists():break
    time.sleep(.1)
else:raise RuntimeError("Mock unavailable")`)
    stage = 'connection diagnostic'
    page.once('dialog', (dialog) => dialog.accept())
    await page.getByRole('button', { name: 'Test connection' }).click()
    await expect(page.getByText(/^Connected \(/)).toBeVisible()
    await page.goto(findingUrl)
    stage = 'AI consent preview'
    const [previewResponse] = await Promise.all([
      page.waitForResponse((r) => r.url() === reviewedPath + '/ai/preview'),
      page.getByRole('button', { name: 'Preview AI input' }).click(),
    ])
    const safe = await previewResponse.json()
    expect(safe.provider).toBe('ollama')
    expect(safe.content.includes(marker)).toBe(false)
    expect(safe.content.includes('fixture-secret')).toBe(false)
    await expect(page.getByText(safe.content, { exact: true })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Allow one send to ollama' })).toBeVisible()
    const [refusal] = await Promise.all([
      page.waitForResponse((r) => r.url() === reviewedPath + '/ai/analyze'),
      page.getByRole('button', { name: 'Do not send' }).click(),
    ])
    expect(refusal.status()).toBe(403)
    await expect(page.getByText(/Declined. Nothing sent/)).toBeVisible()
    console.log('PASS disconnected settings, mock diagnostic, exact safe preview and refusal')
    const send = async () => {
      await page.getByRole('button', { name: 'Preview AI input' }).click()
      await page.getByRole('button', { name: 'Allow one send to ollama' }).click()
    }
    stage = 'failed mock provider'
    await send()
    await expect(page.getByText(/Analysis unavailable/)).toBeVisible()
    await expect(page.getByRole('region', { name: 'Advisory recommendation' })).toHaveCount(0)
    stage = 'mock guidance'
    await send()
    await expect(page.getByText('AI suggestion · pending')).toBeVisible()
    const advice = await (await page.request.get(reviewedPath + '/ai/recommendation')).json()
    expect(advice.state).toBe('pending')
    const aiLogs = compose(['logs', '--no-color', 'backend'])
    for (const value of [safe.ticket, safe.content, advice.guidance.summary])
      expect(aiLogs.includes(value)).toBe(false)
    await expect(page.getByRole('link', { name: 'Evidence E1' })).toHaveAttribute(
      'href',
      '#source-evidence',
    )
    await expect(page.getByRole('link', { name: 'Source history' })).toHaveAttribute(
      'href',
      '#source-history',
    )
    await expect(page.getByText(/Uncertainty unknown/)).toBeVisible()
    await expect(
      page.locator('section[aria-label="Advisory recommendation"] time'),
    ).toHaveAttribute('datetime', advice.created_at)
    stage = 'N15 project change'
    await page.getByText('Back to findings').click()
    await page.getByRole('combobox', { name: 'Project', exact: true }).selectOption(registered.id)
    await expect(page.getByRole('region', { name: 'Advisory recommendation' })).toHaveCount(0)
    await expect(page.getByText('Exact data to send')).toHaveCount(0)
    await page.goBack()
    await page.goBack()
    await expect(page).toHaveURL(findingUrl)
    await expect(page.getByText('AI suggestion · pending')).toBeVisible()
    stage = 'developer read permissions'
    const dev = await browser.newPage({ serviceWorkers: 'block' })
    await dev.route('**/*', (route) => {
      if (new URL(route.request().url()).origin !== origin) {
        external.push(true)
        return route.abort()
      }
      return route.continue()
    })
    await dev.goto(origin + '/login')
    await dev.locator('#login-email').fill('dev@example.invalid')
    await dev.locator('#login-password').fill(devPassword)
    await dev.getByRole('button', { name: 'Sign In' }).click()
    await expect(dev).toHaveURL(origin + '/dashboard')
    stage = 'N10 membership grant'
    // No membership mutation endpoint. Change one fixture row only in this new database.
    const readProject = () => dev.request.get(registeredApi)
    expect((await readProject()).status()).toBe(403)
    const membership = fixtureSql(`
      SET ROLE aegis_owner;
      INSERT INTO project_members (id, project_id, user_id, role)
      SELECT gen_random_uuid(), '${registered.id}', id, 'developer'
      FROM users WHERE email='dev@example.invalid' RETURNING id;
    `).trim()
    expect(membership).toMatch(/^[0-9a-f-]{36}$/)
    const shared = await readProject()
    expect(shared.status()).toBe(200)
    expect((await shared.json()).owner_id).toBe(owner.id)
    expect((await (await dev.request.get(api + '/auth/me')).json()).id).not.toBe(owner.id)
    await dev.setViewportSize({ width: 375, height: 812 })
    await dev.goto(origin + '/findings')
    const picker = dev.getByRole('combobox', { name: 'Project', exact: true })
    await picker.selectOption(registered.id)
    await expect(picker).toHaveValue(registered.id)
    await expect(dev.getByRole('navigation', { name: 'Project evidence' })).toBeVisible()
    await expect(dev.getByText(/Synthetic records only.*Coverage unavailable/)).toBeVisible()
    const fits = () => dev.evaluate(() => document.documentElement.scrollWidth <= innerWidth)
    expect(await fits()).toBe(true)
    await dev.keyboard.press('Control+k')
    const dialog = dev.getByRole('dialog')
    const suggestion = dialog.locator('a').filter({ hasText: registered.name })
    await expect(suggestion).toBeVisible()
    expect(await fits()).toBe(true)

    stage = 'N10 live membership revocation'
    expect(fixtureSql(`
      SET ROLE aegis_owner;
      DELETE FROM project_members WHERE id='${membership}' AND project_id='${registered.id}'
      RETURNING id;
    `).trim()).toBe(membership)
    const revoked = Date.now()
    expect((await readProject()).status()).toBe(403)
    expect((await dev.request.get(registeredApi + '/findings')).status()).toBe(403)
    const remaining = await dev.request.get(api + '/projects')
    expect(remaining.status()).toBe(200)
    expect((await remaining.json()).items.map((p) => p.id)).toEqual([projectId])
    // Observe the active list refresh without navigation, reload or a forced UI request.
    await expect(dialog.locator('a').filter({ hasText: 'Synthetic release fixture' })).toBeVisible()
    await expect(dev.locator('body')).not.toContainText(registered.name, { timeout: 25000 })
    await expect(suggestion).toHaveCount(0)
    await expect(dialog.locator('a').filter({ hasText: 'Synthetic release fixture' })).toBeVisible()
    await dev.keyboard.press('Escape')
    await expect(picker).toHaveValue('')
    await expect(dev.getByText('Project unavailable.')).toBeVisible()
    await expect(dev.locator('body')).not.toContainText(registered.url)
    const elapsed = Date.now() - revoked
    await picker.selectOption(projectId)
    await dev.goBack()
    await expect(dev.getByText('Project unavailable.')).toBeVisible()
    await dev.reload()
    await expect(dev.getByText('Project unavailable.')).toBeVisible()
    await expect(dev.locator('body')).not.toContainText(registered.name)
    await expect(dev.locator('body')).not.toContainText(registered.url)
    expect(await fits()).toBe(true)
    expect((await dev.request.get(api + '/auth/me')).status()).toBe(200)
    expect((await page.request.get(registeredApi)).status()).toBe(200)
    expect(external).toHaveLength(0)
    console.log('PASS N10 developer 403/200/403, search and picker cleared, Back, reload, 375px', elapsed, 'ms')
    await dev.setViewportSize({ width: 1280, height: 720 })
    stage = 'developer read permissions'
    await dev.goto(findingUrl)
    await expect(dev.getByText(/Read-only · Only guidance/)).toBeVisible()
    expect((await dev.request.get(config)).status()).toBe(403)
    expect(await (await dev.request.get(reviewedPath + '/ai/recommendation')).json()).toBeNull()
    const devHeaders = {
      'X-CSRF-Token': (await dev.context().cookies()).find((c) => c.name === 'csrf').value,
    }
    for (const action of [
      'preview',
      'recommendation/' + advice.id + '/approve',
      'recommendation/' + advice.id + '/reject',
    ]) {
      expect(
        (await dev.request.post(reviewedPath + '/ai/' + action, { headers: devHeaders })).status(),
      ).toBe(403)
    }
    stage = 'head approval'
    await page.getByRole('button', { name: 'Approve for project' }).click()
    await expect(page.getByText('AI suggestion · approved')).toBeVisible()
    await dev.reload()
    await expect(dev.getByText('AI suggestion · approved')).toBeVisible()
    await expect(
      dev.getByRole('button', { name: /Preview AI input|Withdraw approval|Reject suggestion/ }),
    ).toHaveCount(0)
    stage = 'withdraw advisory'
    await page.getByRole('button', { name: 'Withdraw approval' }).click()
    await expect(page.getByText('AI suggestion · rejected')).toBeVisible()
    await expect(dev.getByRole('region', { name: 'Advisory recommendation' })).toHaveCount(0, {
      timeout: 12000,
    })
    console.log('PASS N15 open developer view cleared after withdrawal')
    await dev.reload()
    await expect(dev.getByText(/Read-only · Only guidance/)).toBeVisible()
    expect(await (await dev.request.get(reviewedPath + '/ai/recommendation')).json()).toBeNull()
    stage = 'remediation assignment'
    const open = (await (await page.request.get(projectFindings)).json()).find(
      (item) => item.status === 'open',
    )
    const taskUrl = origin + '/findings/' + open.id + '?projectId=' + projectId
    await page.goto(taskUrl)
    await page.getByLabel('Task owner').selectOption({ label: 'Developer' })
    await page.getByLabel('Due date (UTC)').fill('2020-01-01')
    await page.getByLabel('Assignment rationale').fill('Review synthetic component')
    await page.getByRole('button', { name: 'Assign task' }).click()
    await expect(page.getByText(/Overdue/)).toBeVisible()
    stage = 'remediation submission'
    await dev.goto(taskUrl)
    await dev.getByLabel(/Progress .*submits/).fill('100')
    await dev.getByRole('button', { name: 'Save progress' }).click()
    await expect(dev.getByText(/awaiting review · 100%/)).toBeVisible()
    await expect(dev.getByRole('button', { name: 'Approve task' })).toHaveCount(0)
    await dev.getByRole('button', { name: 'User menu' }).click()
    await dev.getByRole('menuitem', { name: 'Sign out' }).click()
    await expect(dev).toHaveURL(origin + '/login')
    await dev.goBack()
    await expect(dev).toHaveURL(origin + '/login')
    await expect(dev.getByRole('region', { name: 'Advisory recommendation' })).toHaveCount(0)
    expect((await dev.request.get(reviewedPath + '/ai/recommendation')).status()).toBe(401)
    await dev.close()
    console.log('PASS N15 project change and signed out Back navigation')
    stage = 'remediation review after logout'
    await page.reload()
    await page.getByRole('button', { name: 'Approve task' }).click()
    await expect(page.getByText(/approved · 100%/)).toBeVisible()
    expect((await (await page.request.get(projectFindings + '/' + open.id)).json()).status).toBe(
      'open',
    )
    console.log(
      'PASS remediation assignment, overdue, developer submission, logout and separate task approval',
    )
    await page.goto(findingUrl)
    await page.reload()
    await expect(page.getByText('AI suggestion · rejected')).toBeVisible()
    expect(await (await page.request.get(reviewedPath + '/history')).json()).toEqual([fixed])
    expect((await page.request.delete(config, { headers: fixture.headers })).status()).toBe(204)
    console.log('PASS quota failure, successful review, developer access, withdrawal and reload')
  }
  await page.getByText('Back to findings').click()
  await expect(page.getByText('1 of 2 findings')).toBeVisible()
  stage = 'dashboard exclusions'
  await page.goto(origin + '/dashboard')
  await expect(
    page
      .getByRole('region', { name: 'Key security metrics' })
      .getByText('Unavailable', { exact: true }),
  ).toHaveCount(2)
  console.log(
    'PASS synthetic group, two sources, one fixed, redacted history and dashboard exclusions',
  )
  stage = 'CLI findings'
  const cli = (...args) =>
    JSON.parse(
      execFileSync(
        process.env.AEGIS_TEST_CLI ?? root + 'cli/.venv/bin/aegis',
        ['--release', '--port', String(port), 'findings', ...args],
        {
          input: cookies.find((c) => c.name === 'session').value + '\n',
          encoding: 'utf8',
          stdio: 'pipe',
        },
      ),
    )
  expect(cli('list', projectId)).toHaveLength(2)
  const shown = cli('show', projectId, findingId)
  expect(shown.status).toBe('fixed')
  expect(shown.observation).toEqual(saved.observations[0])
  console.log('PASS CLI list and show match browser project')
  stage = 'deep link and socket'
  await page.goto(path)
  await expect(
    page.getByText('Simulation completed. No security assessment was performed.', { exact: true }),
  ).toBeVisible()
  const connection = page.waitForEvent('websocket')
  await page.reload()
  const ws = await connection
  expect(ws.url()).toBe(origin.replace('http:', 'ws:') + '/api/v1/ws/scans/' + job)
  await expect(
    page.getByText('Simulation completed. No security assessment was performed.', { exact: true }),
  ).toBeVisible()
  const frame = ws.waitForEvent('framereceived', {
    predicate: (event) => event.payload.toString().includes('Release socket delivery'),
    timeout: 15000,
  })
  python(`
import os, redis, time, json
from app.services.scan_state import build_event_envelope, scan_channel
r = redis.Redis.from_url(os.environ['REDIS_URL'], socket_timeout=2)
channel = scan_channel("${job}")
for _ in range(80):
    if r.pubsub_numsub(channel)[0][1]:
        break
    time.sleep(.1)
event = build_event_envelope("scan.log", {"jobId":"${job}", "scanner":"fixture",
    "message":"Release socket delivery", "level":"info", "timestamp":"2026-12-22T00:00:00Z"})
assert r.publish(channel, json.dumps(event)) >= 1
r.set("release:fixture", "persisted")
`)
  const event = JSON.parse((await frame).payload.toString())
  expect(event.job_id).toBe(job)
  expect(event.payload.message).toBe('Release socket delivery')
  await expect(page.getByText('[fixture] Release socket delivery', { exact: true })).toBeVisible()
  console.log('PASS hard reload and Redis to browser WebSocket delivery')
  const cached = process.argv.includes('--cached')
  const installation = secret()
  const providerCanary = secret()
  const provision = () =>
    python(`
import os
with open(os.environ['AI_INSTALLATION_KEY_FILE'], 'xb', opener=lambda path, flags: os.open(path, flags, 0o600)) as stream:
    stream.write(bytes.fromhex("${installation}"))
`)
  if (cached) {
    stage = 'private settings'
    provision()
    await page.goto(origin + '/ai-settings')
    await expect(page.getByText('Configuration empty')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Test connection' })).toBeDisabled()
    await expect(page.locator('#ai-api-key')).toHaveAttribute('type', 'password')
    await page.locator('#ai-api-key').fill(providerCanary)
    await page.getByRole('button', { name: 'Save Configuration' }).click()
    await expect(page.getByText('Configuration disabled')).toBeVisible()
    await expect(page.locator('#ai-api-key')).toHaveCount(0)
    await expect(page.getByText('••••••••', { exact: true })).toBeVisible()
    const content = await page.evaluate(() =>
      JSON.stringify([document.body.innerHTML, localStorage, sessionStorage]),
    )
    const logs = compose(['logs', '--no-color', 'backend'])
    stage = 'credential export'
    const dump = compose([
      'exec',
      '-T',
      'postgres',
      'pg_dump',
      '-U',
      'postgres',
      '--data-only',
      'aegis',
    ])
    expect(dump.includes('ai_provider_configs')).toBe(true)
    expect(dump.includes('v1:')).toBe(true)
    for (const value of [providerCanary, installation]) {
      expect(dump.includes(value)).toBe(false)
      expect(dump.includes(Buffer.from(value, 'hex').toString('base64'))).toBe(false)
      expect(content.includes(value)).toBe(false)
      expect(logs.includes(value)).toBe(false)
    }
  }
  stage = 'restart'
  await page.goto('about:blank')
  compose(['stop'])
  expect(compose(['ps', '--status', 'running', '-q']).trim()).toBe('')
  compose(['up', '-d', '--no-build', '--force-recreate', '--wait', '--wait-timeout', '120'])
  python(
    "import os,redis; assert redis.Redis.from_url(os.environ['REDIS_URL']).get('release:fixture') == b'persisted'",
  )
  await page.goto(path)
  await expect(page).toHaveURL(path)
  expect((await (await page.request.get(api + '/scans/' + job)).json()).job.id).toBe(job)
  if (cached) {
    stage = 'installation key recovery'
    const config = api + '/ai/config'
    const readConfig = async () => (await page.request.get(config)).json()
    expect((await readConfig()).state).toBe('locked')
    provision()
    const restored = await readConfig()
    expect(restored.state).toBe('disabled')
    expect(restored.maskedKey).toBe('••••••••')
    expect(JSON.stringify(restored).includes(providerCanary)).toBe(false)
    expect((await page.request.delete(config, { headers: fixture.headers })).status()).toBe(204)
    expect((await readConfig()).state).toBe('empty')
    expect(compose(['logs', '--no-color', 'backend']).includes(providerCanary)).toBe(false)
    console.log('PASS private settings, masked UI, restart lock, key recovery, deletion')
  }
  stage = 'import replay after restart'
  const replay = await page.request.post(imports, fixture)
  expect(replay.status()).toBe(200)
  expect(await replay.json()).toEqual(saved)
  const detail = await (await page.request.get(projectFindings + '/' + findingId)).json()
  expect(detail.status).toBe('fixed')
  expect(detail.status_revision).toBe(1)
  expect(await (await page.request.get(reviewedPath + '/history')).json()).toEqual([fixed])
  console.log('PASS reviewed finding history after restart')
  expect(detail.batch.id).toBe(saved.id)
  expect(detail.observation).toEqual(saved.observations[0])
  console.log('PASS redacted batch, stable finding and replay after restart')
  stage = 'evidence lifecycle'
  const ref = saved.observations[0].evidence_ref
  const evidence = api + '/projects/' + projectId + '/evidence/' + ref
  const read = await page.request.get(evidence)
  expect(read.status()).toBe(200)
  expect(read.headers()['cache-control']).toBe('no-store')
  expect(await read.json()).toEqual(saved.observations[0])
  const bad = await page.request.get(evidence + '?token=' + marker)
  expect(bad.status()).toBe(422)
  expect((await bad.text()).includes(marker)).toBe(false)
  expect((await page.request.delete(evidence)).status()).toBe(403)
  expect((await page.request.delete(evidence, { headers: fixture.headers })).status()).toBe(204)
  expect((await page.request.get(evidence)).status()).toBe(410)
  expect(await (await page.request.get(reviewedPath + '/history')).json()).toEqual([fixed])
  const tombstone = (await (await page.request.get(imports + '/' + saved.id)).json())
    .observations[0]
  expect(tombstone.retention_status).toBe('deleted')
  expect(tombstone.evidence).toEqual({})
  expect(compose(['logs', '--no-color', 'backend']).includes(marker)).toBe(false)
  console.log('PASS evidence retention, rejected query, access logs and deletion')
  if (cached) {
    stage = 'stale guidance'
    await page.goto(origin + '/findings/' + findingId + '?projectId=' + projectId)
    await expect(page.getByText(/Source evidence is stale/)).toBeVisible()
    await expect(page.getByRole('region', { name: 'Advisory recommendation' })).toHaveCount(0)
    expect((await page.request.get(reviewedPath + '/ai/recommendation')).status()).toBe(409)
    console.log('PASS stale evidence withholds advice')
  }
  stage = 'logout'
  await page.getByRole('button', { name: 'User menu' }).click()
  await page.getByRole('menuitem', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(origin + '/login')
  expect((await page.request.get(api + '/auth/me')).status()).toBe(401)
  expect(external).toHaveLength(0)
  stage = 'release diagnostic redaction'
  const diagnostics = compose(['logs', '--no-color', 'backend'])
  for (const value of [
    password,
    devPassword,
    ...cookies.map((cookie) => cookie.value),
    ...['DB_ADMIN', 'DB_PASSWORD', 'REDIS_PASSWORD', 'APP_KEY', 'SERVICE_KEY'].map(
      (key) => env['AEGIS_' + key],
    ),
  ])
    expect(diagnostics.includes(value)).toBe(false)
  console.log('PASS empty release accounts and sanitized runtime diagnostics')
  console.log(
    'PASS recreate, session, database and Redis persistence, CSRF logout',
    browser.version(),
  )
} catch (error) {
  console.error('FAIL', stage, error.stack?.match(/release\.mjs:(\d+)/)?.[1] ?? '')
  process.exitCode = 1
} finally {
  await browser?.close()
  if (started) {
    try {
      compose(['down', '--volumes', '--timeout', '15'])
      console.log('PASS disposable teardown')
    } catch {
      console.error('FAIL disposable teardown', project)
      process.exitCode = 1
    }
  }
}
