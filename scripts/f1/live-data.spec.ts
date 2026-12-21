import { expect, test, type Page } from '@playwright/test'

const project = {
  id: 'allowed',
  name: 'Fixture project',
  url: 'https://fixture.example.test',
  environment: 'staging',
  status: 'active',
  created_at: '2026-01-01T00:00:00Z',
}
async function mock(page: Page) {
  const state = { empty: false, timeout: false, reports: false, requests: [] as string[] }
  await page.route('**/*', (route) => {
    const url = new URL(route.request().url())
    if (url.origin !== 'http://127.0.0.1:4174') return route.abort()
    if (!url.pathname.startsWith('/api/v1/')) return route.continue()
    const path = url.pathname.slice(8)
    state.requests.push(path)
    const send = (json: unknown, status = 200) => route.fulfill({ json, status })
    if (path === 'auth/me')
      return send({ id: 'head', name: 'Test', role: 'head', email: 'a@example.test' })
    if (path === 'projects') return send(state.empty ? [] : [project])
    if (path === 'projects/allowed') return send(project)
    if (path === 'scans') return send([])
    if (path === 'scans/completed')
      return send({
        events: [],
        job: {
          id: 'completed',
          project_id: project.id,
          execution_mode: 'real',
          status: 'completed',
          stage: 'Finished',
          progress: 100,
          started_at: '2026-01-01T00:00:00Z',
          finished_at: '2026-01-01T01:00:00Z',
        },
      })
    if (path === 'reports' && state.reports) return send([])
    if (path === 'findings' && state.timeout) return route.abort('timedout')
    return send({ detail: 'Not Found' }, 404)
  })
  return state
}

test('empty account has no fabricated metrics or report action', async ({ page }) => {
  const state = await mock(page)
  state.empty = state.reports = true
  await page.goto('/dashboard')
  await expect(page.getByText('No projects registered yet')).toBeVisible()
  await expect(page.getByLabel('Key security metrics')).toHaveCount(0)
  await page.goto('/reports')
  await expect(page.getByText('No authorized projects')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Generate Report' })).toHaveCount(0)
})

test('missing features have unavailable states and no live success controls', async ({ page }) => {
  const state = await mock(page)
  for (const [url, title] of [
    ['/reports', 'Reports unavailable'],
    ['/findings', 'Findings unavailable'],
    ['/retesting', 'Retesting unavailable'],
    ['/ai-settings', 'AI settings unavailable'],
    ['/findings/missing', 'Finding unavailable'],
  ]) {
    await page.goto(url)
    await expect(page.getByRole('heading', { name: title })).toBeVisible()
    await expect(
      page.getByRole('button', { name: /Generate Report|Test Connection|Confirm Fix/ }),
    ).toHaveCount(0)
    await expect(page.getByText(/0 open|0 Critical|No findings match/i)).toHaveCount(0)
  }
  expect(state.requests.some((path) => path.includes('prj-auth-gw'))).toBe(false)
})

test('unknown project or job never falls back to another project', async ({ page }) => {
  const state = await mock(page)
  for (const url of ['/retest/missing', '/findings?projectId=missing', '/scans/missing/retest']) {
    await page.goto(url)
    await expect(
      page.getByRole('heading', { name: /Project unavailable|Scan unavailable/ }),
    ).toBeVisible()
  }
  expect(state.requests).not.toContain('retest/diff')
  await page.goto('/scans/missing')
  await expect(page.getByText('Scan not found')).toBeVisible()
  await page.goto('/unknown-feature')
  await expect(page.getByText('Page not found')).toBeVisible()
})

test('report selector uses the authorized project list', async ({ page }) => {
  const state = await mock(page)
  state.reports = true
  await page.goto('/reports')
  await page.getByRole('button', { name: 'Generate Report' }).first().click()
  await expect(page.getByRole('dialog').getByText(project.name)).toBeVisible()
  await expect(page.locator('#rep-range')).not.toHaveValue(/2026-11-15/)
})

test('missing findings leave project data visible without zero risk', async ({ page }) => {
  await mock(page)
  await page.goto('/dashboard')
  await expect(page.getByText(project.name)).toBeVisible()
  await expect(page.getByText('Findings unavailable', { exact: true }).first()).toBeVisible()
  await expect(page.getByText(/No findings recorded|0 confirmed|0 regressed/)).toHaveCount(0)
  await page.goto('/scans/completed')
  await expect(page.getByText('Findings unavailable', { exact: true }).first()).toBeVisible()
  await expect(page.getByText(/ready for triage|Stage 1 of|View Findings/)).toHaveCount(0)
})

test('timed out findings never show zero risk', async ({ page }) => {
  const state = await mock(page)
  state.timeout = true
  await page.goto('/findings')
  await expect(page.getByRole('heading', { name: 'Findings unavailable' })).toBeVisible()
  await expect(page.getByText(/0 open|0 Critical|No findings match/i)).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Retry' })).toBeVisible()
})
