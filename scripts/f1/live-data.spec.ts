import { expect, test, type Page } from '@playwright/test'

const project = {
  id: '54d77786-c54d-41e8-9f36-b3aca56369ed',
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
    if (path === 'projects/' + project.id) return send(project)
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
    if (path === 'projects/' + project.id + '/reports' && state.reports) return send([])
    if (state.timeout && path === 'projects/' + project.id + '/finding-groups') return send([])
    if (state.timeout && path === 'projects/' + project.id + '/findings') return route.abort('timedout')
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
  const base = 'projects/' + project.id
  const missing = '56990c96-8b13-4b3a-bfa5-9d086b90accb'
  await page.goto('/reports')
  await expect(page.getByRole('button', { name: /Generate report/i })).toHaveCount(0)
  for (const [url, title, request] of [
    ['/reports?projectId=' + project.id, 'Reports unavailable. Retry', base + '/reports'],
    ['/findings?projectId=' + project.id, 'Data unavailable.', base + '/findings'],
    ['/retest/' + project.id, 'Retry loading imports', base + '/report-imports'],
    ['/ai-settings', 'AI settings unavailable', 'ai/config'],
    ['/findings/' + missing + '?projectId=' + project.id, 'Data unavailable.', base + '/findings/' + missing],
  ]) {
    await page.goto(url)
    await expect(page.getByText(title).first()).toBeVisible()
    expect(state.requests).toContain(request)
    await expect(page.getByText(/Report generated|No unexpired reports|Download PDF/i)).toHaveCount(0)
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
      page.getByText(url.startsWith('/scans/') ? /Job comparisons are unavailable/ : 'Project unavailable.'),
    ).toBeVisible()
  }
  expect(state.requests.filter((path) => path.startsWith('projects/') || path === 'retest/diff')).toEqual([])
  await page.goto('/scans/missing')
  await expect(page.getByText('Scan not found')).toBeVisible()
  await page.goto('/unknown-feature')
  await expect(page.getByText('Page not found')).toBeVisible()
})

test('report selector uses the authorized project list', async ({ page }) => {
  const state = await mock(page)
  state.reports = true
  await page.goto('/reports')
  const selector = page.getByRole('combobox', { name: 'Report project' })
  await expect(selector).toHaveValue('')
  await expect(selector.locator('option')).toHaveText(['Choose project', project.name])
  await selector.selectOption(project.id)
  await expect(page.getByText('No unexpired reports on this page.')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Generate report', exact: true })).toBeEnabled()
  await expect(page.locator('#rep-range')).toHaveCount(0)
  expect(state.requests).toContain('projects/' + project.id + '/reports')
})

test('missing findings leave project data visible without zero risk', async ({ page }) => {
  await mock(page)
  await page.goto('/dashboard')
  await expect(page.getByRole('table').getByText(project.name)).toBeVisible()
  await expect(page.getByText('Findings unavailable', { exact: true }).first()).toBeVisible()
  await expect(page.getByText(/No findings recorded|0 confirmed|0 regressed/)).toHaveCount(0)
  await page.goto('/scans/completed')
  await expect(page.getByText('Findings unavailable', { exact: true }).first()).toBeVisible()
  await expect(page.getByText(/ready for triage|Stage 1 of|View Findings/)).toHaveCount(0)
})

test('timed out findings never show zero risk', async ({ page }) => {
  const state = await mock(page)
  state.timeout = true
  await page.goto('/findings?projectId=' + project.id)
  await expect(page.getByRole('alert').filter({ hasText: 'Data unavailable.' })).toBeVisible()
  expect(state.requests).toContain('projects/' + project.id + '/findings')
  await expect(page.getByText(/0 open|0 Critical|No findings match/i)).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Retry' })).toBeVisible()
})

for (const [mode, path] of [
  ['simulation', 'local_fixture'],
  ['orchestration_test', 'fake_supervisor'],
]) {
  test(`${mode} shows unavailable coverage without fetching project findings`, async ({ page }) => {
    const state = await mock(page)
    const job = {
      id: 'offline', project_id: project.id, status: 'completed', progress: 100,
      stage: 'completed', execution_mode: mode, depth: 'blackbox', profile: 'passive',
      result_summary: {
        mode, execution_path: path, is_security_assessment: false,
        coverage: 'unavailable', findings_count: 0,
      },
    }
    await page.route('http://127.0.0.1:4174/api/v1/scans/offline', (route) =>
      route.fulfill({ json: { job, events: [] } }))
    await page.goto('/scans/offline')
    await expect(page.getByText('Security coverage', { exact: true })).toBeVisible()
    await expect(page.getByText('Unavailable', { exact: true }).first()).toBeVisible()
    await expect(page.getByText('No (non-assessment)', { exact: true })).toBeVisible()
    await expect(page.getByText(mode, { exact: true })).toBeVisible()
    await expect(page.getByText(mode === 'simulation' ? /Simulation completed/ : /fake supervisor/)).toBeVisible()
    await expect(page.getByText('Findings Count')).toHaveCount(0)
    expect(state.requests).not.toContain('findings')
  })
}

test('workspace search follows authorized projects and hides admin pages from developers', async ({
  page,
}) => {
  const state = await mock(page)
  await page.route('**/api/v1/auth/me', (route) =>
    route.fulfill({
      json: {
        id: 'developer',
        name: 'Fixture Developer',
        email: 'fixture@example.test',
        role: 'developer',
      },
    }),
  )
  await page.goto('/projects/new/details')
  const owner = page.getByLabel('Owner', { exact: true })
  await expect(owner).toHaveValue('Fixture Developer')
  await expect(owner).not.toBeEditable()
  await page.goto('/dashboard')
  await expect(page.getByRole('table').getByText(project.name)).toBeVisible()
  await expect(page.getByRole('table').getByText('Approved')).toHaveCount(0)
  await page.keyboard.press('Control+k')
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByRole('textbox')).toBeFocused()
  await expect(
    dialog.getByRole('link', { name: /AI Settings|Audit Logs/ }),
  ).toHaveCount(0)
  await dialog.getByRole('textbox').fill('fixture.example.test')
  await expect(
    dialog.getByRole('link', { name: /Fixture project/ }),
  ).toHaveAttribute('href', '/projects/' + project.id)
  await page.keyboard.press('Escape')
  await expect(dialog).not.toBeVisible()
  await page.getByRole('table').getByRole('link', { name: 'Findings' }).click()
  await expect(page).toHaveURL('/findings?projectId=' + project.id)
  await expect(
    page.getByRole('combobox', { name: 'Project', exact: true }),
  ).toHaveValue(project.id)
  state.empty = true
  await page.reload()
  await expect(page.getByText('No accessible projects.')).toBeVisible()
  await page.setViewportSize({ width: 375, height: 812 })
  await page.getByRole('button', { name: 'Search projects and pages' }).click()
  await expect(dialog.getByText('No matching projects')).toBeVisible()
  await dialog.getByRole('link', { name: 'Reports', exact: true }).click()
  await expect(page.getByText('No authorized projects')).toBeVisible()
  await expect(dialog).not.toBeVisible()
})

const other = {
  ...project,
  id: '78e1b55f-8384-4313-adbc-d3a23658bcc5',
  name: 'Orchid private workspace',
  url: 'https://orchid.invalid',
  owner_id: 'other',
}

async function noOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
}

test('workspace forgets revoked membership on a selected project and rechecks search', async ({
  page,
}) => {
  await mock(page)
  await page.setViewportSize({ width: 375, height: 812 })
  let member = true
  let release!: () => void
  const held = new Promise<void>((resolve) => {
    release = resolve
  })
  let delay = false
  await page.route('**/api/v1/auth/me', (route) =>
    route.fulfill({
      json: {
        id: 'primary',
        role: 'developer',
        name: 'Primary owner',
        email: 'primary@example.test',
      },
    }),
  )
  await page.route(/\/api\/v1\/projects\?/, async (route) => {
    if (delay) await held
    return route.fulfill({
      json: [{ ...project, owner_id: 'primary' }, ...(member ? [other] : [])],
    })
  })
  await page.route('**/projects/' + other.id + '/**', (route) =>
    route.fulfill(member ? { json: [] } : { json: {}, status: 403 }),
  )
  await page.goto('/findings')
  const picker = page.getByRole('combobox', { name: 'Project', exact: true })
  await expect(picker).toBeVisible()
  await picker.focus()
  await page.keyboard.press('End')
  await expect(picker).toHaveValue(other.id)
  await expect(page.getByText(/Synthetic records only.*Coverage unavailable/)).toBeVisible()
  await noOverflow(page)
  await page.keyboard.press('Control+k')
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByRole('textbox')).toBeFocused()
  await dialog.getByRole('textbox').fill('orchid')
  const suggestion = dialog.getByRole('link', { name: /Orchid/ })
  await expect(suggestion).toBeVisible()
  await page.keyboard.press('Tab')
  await expect(suggestion).toBeFocused()
  await noOverflow(page)
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  member = false
  delay = true
  await page.keyboard.press('Control+k')
  await expect(dialog.getByText('Loading projects…')).toBeVisible()
  await expect(suggestion).toHaveCount(0)
  release()
  await expect(dialog.getByRole('link', { name: /Fixture project/ })).toBeVisible()
  await expect(suggestion).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(picker).toHaveValue('')
  await expect(page.getByText('Project unavailable.')).toBeVisible()
  await expect(page.locator('body')).not.toContainText(other.name)
  await expect(page.locator('body')).not.toContainText(other.url)
  await picker.selectOption(project.id)
  await page.goBack()
  await expect(page.getByText('Project unavailable.')).toBeVisible()
  await expect(page.locator('body')).not.toContainText(other.name)
  await noOverflow(page)
})

test('workspace drops a stale selection after a project denial without signing out', async ({
  page,
}) => {
  await mock(page)
  let allowed = true
  await page.route(/\/api\/v1\/projects\?/, (route) =>
    route.fulfill({ json: allowed ? [project, other] : [project] }),
  )
  await page.route('**/projects/' + other.id + '/**', (route) => {
    allowed = false
    return route.fulfill({ status: 403, json: {} })
  })
  await page.goto('/findings')
  await page.getByRole('combobox', { name: 'Project', exact: true }).selectOption(other.id)
  await expect(page.getByText('Project unavailable.')).toBeVisible()
  await expect(page.locator('body')).not.toContainText(other.name)
  await expect(page.getByRole('button', { name: 'User menu' })).toBeVisible()
})

test('workspace rechecks a keyboard-opened project even when detail data is cached', async ({
  page,
}) => {
  const state = await mock(page)
  await page.route('**/projects/' + project.id + '/scan-config', (route) =>
    route.fulfill({ status: 404, json: { detail: 'Scan configuration not found for project' } }),
  )
  await page.goto('/dashboard')
  await expect(page.getByRole('table')).toBeVisible()
  await page.keyboard.press('Control+k')
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('textbox').fill(project.url)
  const link = dialog.getByRole('link', { name: /Fixture project/ })
  await expect(link).toBeVisible()
  await page.keyboard.press('Tab')
  await expect(link).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: project.name })).toBeVisible()
  await expect(page.getByText('Pending Approval')).toBeVisible()
  await expect(dialog).toHaveCount(0)
  state.empty = true
  await page.keyboard.press('Control+k')
  await expect(dialog.getByText('No matching projects')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByText('Project not found')).toBeVisible()
  await expect(page.locator('body')).not.toContainText(project.name)
  await expect(page.locator('body')).not.toContainText(project.url)
})

test('finding pages cancel pending reads when the selected project changes', async ({ page }) => {
  const state = await mock(page)
  await page.route(/\/api\/v1\/projects\?/, (route) => route.fulfill({ json: [project, other] }))
  const path = '/api/v1/projects/' + project.id + '/findings'
  const oldPage = (url: string) => new URL(url).pathname === path
  const pending = page.waitForRequest((r) => oldPage(r.url()))
  let release!: () => void
  const held = new Promise<void>((resolve) => { release = resolve })
  const json = { findings: [], groups: [], total: 0, matched: 0, offset: 0, sources: [] }
  await page.route('**/projects/' + project.id + '/findings?*', async (route) => {
    await held
    await route.fulfill({ json: { ...json, total: 99, sources: ['stale'] } })
  })
  await page.route('**/projects/' + other.id + '/findings?*', (route) => route.fulfill({ json }))
  await page.goto('/findings?projectId=' + project.id)
  const params = new URL((await pending).url()).searchParams
  expect(params.get('view')).toBe('page')
  expect(params.get('limit')).toBe('10')
  const cancelled = page.waitForEvent('requestfailed', (r) => oldPage(r.url()))
  await page.getByRole('combobox', { name: 'Project', exact: true }).selectOption(other.id)
  await expect(page.getByText('0 of 0 findings')).toBeVisible()
  release()
  expect((await cancelled).failure()?.errorText).toContain('ABORTED')
  await expect(page.getByText('0 of 0 findings')).toBeVisible()
  await expect(page.locator('body')).not.toContainText('stale')
  expect(state.requests.some((path) => path.endsWith('/finding-groups'))).toBe(false)
})
