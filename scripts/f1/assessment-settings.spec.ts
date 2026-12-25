import { expect, test, type Page } from '@playwright/test'
import type { AssessmentConfig } from '../../src/types/domain'

const first: AssessmentConfig = {
  depth: 'blackbox',
  profile: 'passive',
  modules: ['httpx'],
  concurrency: 2,
  durationSeconds: 1800,
  rateLimit: 10,
}
const second: AssessmentConfig = {
  depth: 'deep',
  profile: 'active',
  modules: ['nuclei', 'testssl'],
  concurrency: 7,
  durationSeconds: 5400,
  rateLimit: 40,
}

function fixture() {
  const projects = ['alpha', 'beta'].map((id) => ({
    id,
    name: id,
    url: 'https://' + id + '.example.test',
    environment: 'staging',
    status: 'active',
    created_at: '2026-01-01T00:00:00Z',
  }))
  const configs = new Map([
    ['alpha', first],
    ['beta', second],
  ])
  const scope = {
    domains: ['alpha.example.test'],
    ports: [443],
    cidrs: [],
    paths: [],
    approved: true,
  }
  const calls = {
    creates: 0,
    approvals: 0,
    jobs: 0,
    writes: [] as string[],
    reads: [] as string[],
  }
  const options = { role: 'head', user: 'one', fail: false, invalid: false, updatedAt: '2026-01-01T00:00:00.000001Z', waitAlpha: Promise.resolve() }
  async function attach(page: Page) {
    await page.route('**/*', async (route) => {
      const request = route.request()
      const url = new URL(request.url())
      if (url.origin !== 'http://127.0.0.1:4174') return route.abort()
      if (!url.pathname.startsWith('/api/')) return route.continue()
      const path = url.pathname.slice('/api/v1/'.length)
      const reply = (json: unknown, status = 200) => route.fulfill({ json, status })
      if (path === 'auth/me')
        return reply({
          id: options.user,
          name: 'Test',
          role: options.role,
          email: 'a@example.test',
        })
      if (path === 'projects') {
        if (request.method() === 'POST') {
          calls.creates++
          configs.delete('alpha')
          return reply(projects[0], 201)
        }
        return reply({ items: projects, total: 2 })
      }
      if (path === 'scans' || path === 'findings') return reply([])
      const [, id, action, sub] = path.split('/')
      if (action === 'scans' && request.method() === 'POST') calls.jobs++
      if (!projects.some((p) => p.id === id)) return reply({}, 404)
      if (!action) return reply(projects.find((p) => p.id === id))
      if (action === 'scope') {
        if (sub === 'validate')
          return reply({
            dnsResolves: true,
            noOutOfScopeRedirects: true,
            privateRangeDeclared: true,
            noBlockedDestinations: true,
          })
        if (request.method() === 'PUT')
          return reply({ ...scope, approved: false, project_id: id, revision: 3 })
        if (sub === 'approve') {
          calls.approvals++
          if (request.postDataJSON().expected_revision !== 3) return reply({}, 409)
          return reply({ ...scope, project_id: id, revision: 4 })
        }
        return reply(scope)
      }
      if (action !== 'scan-config') return reply({}, 404)
      if (request.method() === 'PUT') {
        calls.writes.push(id)
        if (options.fail) return reply({ detail: 'Fixture failure' }, 500)
        if (options.invalid) return reply({ detail: 'Invalid settings' }, 422)
        if (configs.has(id) && url.searchParams.get('expected_updated_at') !== options.updatedAt)
          return reply({ detail: 'Conflict' }, 409)
        configs.set(id, request.postDataJSON())
      } else {
        if (id === 'alpha') await options.waitAlpha
        calls.reads.push(id)
      }
      return configs.has(id)
        ? reply({ ...configs.get(id), project_id: id, updated_at: options.updatedAt })
        : reply({ detail: 'Scan configuration not found for project' }, 404)
    })
  }
  return { attach, calls, configs, options }
}

async function checkForm(page: Page, config: AssessmentConfig) {
  await expect(
    page.getByRole('button', {
      name: config.depth === 'deep' ? /Deep Assessment/ : /Black-box/,
    }),
  ).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('#profile-' + config.profile)).toBeChecked()
  const checked = page.locator('[id^="module-"][aria-checked=true]')
  await expect(checked).toHaveCount(config.modules.length)
  for (const id of config.modules) await expect(page.locator('#module-' + id)).toBeChecked()
  await expect(page.getByText(config.concurrency + ' workers', { exact: true })).toBeVisible()
  await expect(page.getByText(config.durationSeconds + ' s (', { exact: false })).toBeVisible()
  await expect(page.getByText(config.rateLimit + ' req/s', { exact: true })).toBeVisible()
}

test('out-of-order projects, isolated drafts, retry and fresh session', async ({
  page,
  browser,
}) => {
  const { attach, calls, configs, options } = fixture()
  await attach(page)
  let release!: () => void
  options.waitAlpha = new Promise((resolve) => {
    release = resolve
  })
  await page.goto('/projects')
  await expect.poll(() => calls.reads).toEqual(['beta'])
  await page.locator('a[href="/projects/beta"]').click()
  await page.getByRole('link', { name: 'Edit assessment settings' }).click()
  release()
  await expect.poll(() => calls.reads).toEqual(['beta', 'alpha'])
  await checkForm(page, second)
  await page.getByLabel('Increase Rate Limit').click()
  await page.goto('/projects/alpha?edit=settings')
  await checkForm(page, first)
  await page.getByLabel('Increase Max Concurrency').click()
  await page.reload()
  const changed = { ...first, concurrency: 3 }
  await checkForm(page, changed)
  options.user = 'two'
  await page.reload()
  await checkForm(page, first)
  options.user = 'one'
  await page.reload()
  await checkForm(page, changed)
  options.fail = true
  await page.getByRole('button', { name: 'Save settings' }).click()
  await expect(page.getByRole('alert').filter({ hasText: 'Could not save' })).toBeVisible()
  expect(configs.get('alpha')).toEqual(first)
  options.fail = false
  await page.getByRole('button', { name: 'Retry save' }).click()
  await expect(page).toHaveURL(/\/projects\/alpha$/)
  expect(calls.writes).toEqual(['alpha', 'alpha'])
  expect(configs.get('alpha')).toEqual(changed)
  await page.getByRole('link', { name: 'Edit assessment settings' }).click()
  await checkForm(page, changed)
  await page.goto('/projects/beta?edit=settings')
  await checkForm(page, { ...second, rateLimit: 45 })
  const clean = await browser.newPage()
  await attach(clean)
  await clean.goto('/projects/alpha?edit=settings')
  await checkForm(clean, changed)
  await clean.goto('/projects/beta?edit=settings')
  await checkForm(clean, second)
  options.role = 'developer'
  await clean.reload()
  await expect(clean.getByText('Assessment settings', { exact: true })).toBeVisible()
  await expect(clean.getByRole('link', { name: 'Edit assessment settings' })).toHaveCount(0)
  await expect(clean.getByRole('button', { name: 'Save settings' })).toHaveCount(0)
  await clean.close()
  expect(calls.jobs).toBe(0)
})

test('registration preserves six fields on Back, reload and failed save without duplicate approval', async ({
  page,
  browser,
}) => {
  const { attach, calls, configs, options } = fixture()
  await attach(page)
  await page.goto('/projects/new/details')
  await page.getByLabel('Project Name').fill('alpha')
  await page.getByLabel('Target URL').fill('https://alpha.example.test')
  const next = page.getByRole('button', { name: 'Continue' })
  const back = page.getByRole('button', { name: 'Back', exact: true })
  await next.click()
  await page.locator('#scope-domain-input').fill('alpha.example.test')
  await page.getByRole('button', { name: /add domain/i }).click()
  await next.click()
  await page.getByRole('button', { name: /Deep Assessment/i }).click()
  await page.locator('#profile-active').click()
  await page.locator('#module-httpx').click()
  for (const label of ['Max Concurrency', 'Max Duration', 'Rate Limit']) {
    await page.getByLabel('Increase ' + label).click()
  }
  await page.locator('#impact-ack').click()
  const expected = {
    ...second,
    concurrency: 5,
    durationSeconds: 4500,
    rateLimit: 25,
  }
  await checkForm(page, expected)
  await back.click()
  await back.click()
  await next.click()
  await next.click()
  await checkForm(page, expected)
  await page.reload()
  await checkForm(page, expected)
  await page.goto('/projects/alpha?edit=settings')
  await checkForm(page, expected)
  await page.goBack()
  await checkForm(page, expected)
  await next.click()
  await back.click()
  await checkForm(page, expected)
  await next.click()
  options.fail = true
  await page.getByRole('button', { name: /approve scope & create project/i }).click()
  await expect(page.getByRole('alert').filter({ hasText: 'Could not save' })).toBeVisible()
  options.fail = false
  await page.getByRole('button', { name: 'Retry save' }).click()
  await expect(page).toHaveURL(/\/projects\/alpha$/)
  expect(calls.creates).toBe(1)
  expect(calls.approvals).toBe(1)
  expect(calls.writes).toEqual(['alpha', 'alpha'])
  expect(configs.get('alpha')).toEqual(expected)
  const clean = await browser.newPage()
  await attach(clean)
  await clean.goto('/projects/alpha?edit=settings')
  await checkForm(clean, expected)
  expect(calls.jobs).toBe(0)
  await clean.close()
})

test('distinguishes invalid settings from a stale draft after reload', async ({ page }) => {
  const { attach, configs, options } = fixture()
  await attach(page)
  await page.goto('/projects/alpha?edit=settings')
  await checkForm(page, first)
  await page.getByLabel('Increase Max Concurrency').click()
  options.invalid = true
  await page.getByRole('button', { name: 'Save settings' }).click()
  await expect(page.getByRole('alert').filter({ hasText: 'Invalid settings' })).toBeVisible()
  options.invalid = false
  options.updatedAt = '2026-01-01T00:00:00.000002Z'
  configs.set('alpha', second)
  await page.reload()
  await checkForm(page, { ...first, concurrency: 3 })
  await page.getByRole('button', { name: 'Save settings' }).click()
  await expect(page.getByRole('alert').filter({ hasText: 'Settings changed elsewhere' })).toBeVisible()
  expect(configs.get('alpha')).toEqual(second)
  await page.getByRole('button', { name: 'Discard draft and load latest' }).click()
  await checkForm(page, second)
})

test('head must confirm each risky request and cancellation reports cleanup separately', async ({ page }) => {
  const { attach, options } = fixture()
  await attach(page)
  const requests: boolean[] = []
  const job = {
    id: 'fixture-job', project_id: 'beta', ...second, execution_mode: 'simulation',
    status: 'queued', progress: 0, stage: 'queued', cleanup_status: null as string | null,
  }
  await page.route('http://127.0.0.1:4174/api/v1/projects/beta/scans', route => {
    const request = route.request()
    requests.push(request.postDataJSON().acknowledgeRisk === true &&
      request.headers()['x-confirm-risky'] === 'yes')
    return route.fulfill({ status: 201, json: { job_id: job.id, status: job.status, execution_mode: job.execution_mode } })
  })
  await page.route('http://127.0.0.1:4174/api/v1/scans/fixture-job', route =>
    route.fulfill({ json: { job, events: [], next_cursor: null } }))
  await page.route('http://127.0.0.1:4174/api/v1/scans/fixture-job/cancel', route => {
    job.status = 'aborted'
    job.cleanup_status = 'pending'
    return route.fulfill({ json: job })
  })
  options.role = 'developer'
  await page.goto('/projects/beta')
  const run = page.getByRole('button', { name: 'Run Scan' })
  await expect(run).toBeDisabled()
  options.role = 'head'
  await page.reload()
  await run.click()
  const confirm = page.getByRole('button', { name: 'Launch Scan' })
  await expect(confirm).toBeDisabled()
  await page.locator('#confirm-entity-input').fill('beta')
  await page.getByRole('button', { name: 'Cancel', exact: true }).click()
  await run.click()
  await expect(confirm).toBeDisabled()
  expect(requests).toEqual([])
  await page.locator('#confirm-entity-input').fill('beta')
  await confirm.click()
  await expect(page).toHaveURL(/\/scans\/fixture-job$/)
  expect(requests).toEqual([true])
  await page.getByRole('button', { name: 'Abort Scan' }).click()
  await page.locator('#confirm-entity-input').fill(job.id)
  await page.getByRole('alertdialog').getByRole('button', { name: 'Abort Scan' }).click()
  await expect(page.getByText('Cleanup pending')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Abort Scan' })).toHaveCount(0)
  job.cleanup_status = 'completed'
  await page.reload()
  await expect(page.getByText('Cleanup completed')).toBeVisible()
  expect(requests).toEqual([true])
})
