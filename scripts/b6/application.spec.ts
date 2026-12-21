import { appendFileSync, existsSync, writeFileSync } from 'node:fs'
import { expect, test, type Page } from '@playwright/test'

const origin = process.env.B6_ORIGIN ?? ''
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(origin)) throw Error('Use verify_test --b6')
const api = origin + '/api/v1'
const record = (step: string) => appendFileSync('checks', step + '\n')
const settings = {
  depth: 'blackbox',
  profile: 'passive',
  modules: ['httpx', 'nuclei', 'testssl'],
  concurrency: 5,
  durationSeconds: 4500,
  rateLimit: 25,
}

test.afterEach(() => {
  for (const error of test.info().errors) {
    const line = error.stack?.match(/application\.spec\.ts:(\d+)/)?.[1]
    if (line) record('FAIL browser assertion line ' + line)
  }
})

async function login(page: Page, role: 'head' | 'developer') {
  await page.goto(origin + '/login')
  await page.locator('#login-email').fill(role + '@example.invalid')
  await page.locator('#login-password').fill(process.env['B6_' + role.toUpperCase()] ?? '')
  await page.getByRole('button', { name: 'Sign In' }).click()
  await expect(page).toHaveURL(origin + '/dashboard')
  const me = await page.request.get(api + '/auth/me')
  expect(me.status()).toBe(200)
  expect((await me.json()).role).toBe(role)
  record('PASS ' + role + ' login')
}

async function logout(page: Page, path: string) {
  await page.getByRole('button', { name: 'User menu' }).click()
  await page.getByRole('menuitem', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(origin + '/login')
  expect((await page.request.get(api + path)).status()).toBe(401)
  await page.goto(origin + path)
  await expect(page).toHaveURL(origin + '/login')
  record('PASS logout 401 and protected redirect')
}

test('B6 local dashboard and API retain one project across API restart', async ({ browser }) => {
  let blocked = 0
  async function session() {
    const page = await browser.newPage({ serviceWorkers: 'block' })
    await page.route('**/*', (route) => {
      const req = route.request()
      const url = new URL(req.url())
      if (url.origin !== origin) return route.abort()
      if (
        req.method() !== 'GET' &&
        !/^\/api\/v1\/(auth\/(login|refresh|logout)|projects(\/[a-f0-9-]+\/(scan-config|scope(\/(validate|approve))?))?)$/.test(
          url.pathname,
        )
      ) {
        blocked++
        return route.abort()
      }
      return route.continue()
    })
    page.on('response', (r) => {
      if (r.url().startsWith(api + '/') && (r.request().method() !== 'GET' || r.status() >= 400))
        record('HTTP ' + r.request().method() + ' ' + r.status())
    })
    return page
  }
  const head = await session()
  await login(head, 'head')
  await head.goto(origin + '/projects/new/details')
  await head.getByLabel('Project Name').fill('B6 fixture')
  await head.getByLabel('Target URL').fill('https://project.invalid')
  const next = head.getByRole('button', { name: 'Continue' })
  const created = head.waitForResponse(
    (r) => r.url() === api + '/projects' && r.request().method() === 'POST',
    { timeout: 12000 },
  )
  await next.click()
  const response = await created
  expect(response.status()).toBe(201)
  const id: string = (await response.json()).id
  expect(id).toMatch(/^[a-f0-9-]{36}$/)
  const path = '/projects/' + id
  const scopeCalls: string[] = []
  head.on('response', (response) => {
    const url = response.url()
    if (url.startsWith(api + path + '/scope') && response.request().method() !== 'GET')
      scopeCalls.push(url.slice((api + path).length) + ' ' + response.status())
  })
  record('PASS project creation')
  await head.locator('#scope-domain-input').fill('project.invalid')
  await head.getByRole('button', { name: /add domain/i }).click()
  await next.click()
  await expect(head.getByLabel('Increase Max Concurrency')).toBeVisible()
  expect(scopeCalls).toEqual(['/scope 200', '/scope/validate 200'])
  record('PASS scope saved then validated')
  for (const label of ['Max Concurrency', 'Max Duration', 'Rate Limit'])
    await head.getByLabel('Increase ' + label).click()
  await next.click()
  const approve = head.getByRole('button', { name: /approve scope & create project/i })
  await expect(approve).toBeEnabled()
  await approve.click()
  await expect(head).toHaveURL(origin + path)
  expect(scopeCalls).toEqual(['/scope 200', '/scope/validate 200', '/scope/approve 200'])
  record('PASS wizard save')

  async function verifyProject() {
    await head.reload()
    await expect(head).toHaveURL(origin + path)
    await expect(head.getByText('B6 fixture', { exact: true }).first()).toBeVisible()
    await expect(
      head.getByText('blackbox · passive · httpx, nuclei, testssl · 5 workers · 4500 s · 25 req/s'),
    ).toBeVisible()
    const project = await head.request.get(api + path)
    expect(project.status()).toBe(200)
    expect(await project.json()).toMatchObject({ id, name: 'B6 fixture' })
    const config = await head.request.get(api + path + '/scan-config')
    expect(config.status()).toBe(200)
    const saved = await config.json()
    expect(saved).toMatchObject({ ...settings, project_id: id })
    record('PASS head reload and API six fields')
    return saved
  }
  const saved = await verifyProject()
  const dev = await session()
  await login(dev, 'developer')
  async function denied() {
    await dev.goto(origin + path)
    await expect(dev.getByText('Project not found', { exact: true })).toBeVisible()
    await expect(dev.getByText('B6 fixture')).toHaveCount(0)
    for (const resource of [path, path + '/scan-config', '/audit-logs?project_id=' + id])
      expect((await dev.request.get(api + resource)).status()).toBe(403)
    await dev.goto(origin + '/audit-logs')
    await expect(dev.getByRole('heading', { name: 'Access restricted' })).toBeVisible()
    expect((await dev.request.get(api + '/auth/me')).status()).toBe(200)
    record('PASS developer 403 project configuration and audit')
  }
  await denied()
  writeFileSync('restart', '')
  await expect.poll(() => existsSync('ready'), { timeout: 35000 }).toBe(true)
  expect(await verifyProject()).toEqual(saved)
  await denied()
  await head.goto(origin + '/audit-logs')
  const logs = await head.request.get(api + '/audit-logs?project_id=' + id)
  expect(logs.status()).toBe(200)
  const entries = (await logs.json()).items
  for (const action of ['project.created', 'scan_config.updated']) {
    expect(entries).toContainEqual(
      expect.objectContaining({ action, target: id, result: 'success' }),
    )
    await expect(
      head.getByRole('row').filter({ hasText: action }).filter({ hasText: id }),
    ).toBeVisible()
  }
  record('PASS audit history')
  expect((await head.request.get(api + '/findings')).status()).toBe(404)
  await head.goto(origin + '/findings?projectId=' + id)
  await expect(head.getByText('Findings unavailable', { exact: true })).toBeVisible()
  await expect(head.getByText(/0 open|0 Critical|No findings match/i)).toHaveCount(0)
  record('PASS findings unavailable 404')
  await logout(head, path)
  await logout(dev, path)
  expect(blocked).toBe(0)
  await head.context().close()
  await dev.context().close()
  writeFileSync('complete', '')
})
