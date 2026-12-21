import http from 'node:http'
import { expect, test } from '@playwright/test'

let fixtureServer: http.Server | null = null

test.beforeAll(async () => {
  if (!process.env.E2E_TARGET_URL) {
    fixtureServer = http.createServer((_req, res) => {
      res.writeHead(200, { 'Content-Type': 'text/plain' })
      res.end('fixture-ok')
    })
    await new Promise<void>((resolve) => {
      fixtureServer?.listen(0, '127.0.0.1', () => resolve())
    })
  }
})

test.afterAll(async () => {
  if (fixtureServer) {
    await new Promise<void>((resolve) => fixtureServer?.close(() => resolve()))
    fixtureServer = null
  }
})

test('real-backend orchestration: login -> approve scope -> scan -> project-scoped audit logs -> findings', async ({
  page,
}) => {
  const addr = fixtureServer?.address()
  const localFixtureUrl =
    addr && typeof addr === 'object' ? `http://127.0.0.1:${addr.port}` : 'http://fixture-target:8080'
  const targetUrl = process.env.E2E_TARGET_URL?.trim() || localFixtureUrl
  const targetHost = new URL(targetUrl).hostname
  const targetCidr = process.env.E2E_TARGET_CIDR?.trim() || '172.16.0.0/12'
  const projectName = `O7 Live Target ${Date.now().toString(36)}`

  await page.goto('/login')
  await expect(page.getByRole('heading', { name: 'Sign in to your workspace' })).toBeVisible()

  await page.getByLabel('Work Email').fill('head@local')
  await page.getByLabel('Password', { exact: true }).fill('devpassword')
  await page.getByRole('button', { name: 'Sign In' }).click()

  await expect(page).toHaveURL(/\/dashboard/)

  await page.goto('/projects/new/details')
  await page.getByLabel('Project Name').fill(projectName)
  await page.getByLabel('Target URL').fill(targetUrl)
  await page.getByRole('button', { name: 'Continue' }).click()

  await expect(page).toHaveURL(/\/projects\/new\/scope/)
  await page.locator('#scope-domain-input').fill(targetHost)
  await page.getByRole('button', { name: /add domain/i }).click()
  await page.locator('#scope-cidr-input').fill(targetCidr)
  await page.getByRole('button', { name: /add cidr/i }).click()
  await expect(page.getByRole('button', { name: 'Continue' })).toBeEnabled({ timeout: 10_000 })
  await page.getByRole('button', { name: 'Continue' }).click()

  await expect(page).toHaveURL(/\/projects\/new\/config/)
  await page.getByRole('button', { name: /deep assessment/i }).click()
  await page.getByLabel(/active/i).first().click()
  await page.getByRole('checkbox', { name: /i understand the impact scope/i }).click()
  await expect(page.getByRole('button', { name: 'Continue' })).toBeEnabled()
  await page.getByRole('button', { name: 'Continue' }).click()

  await expect(page).toHaveURL(/\/projects\/new\/review/)
  await page.getByRole('button', { name: /approve scope & create project/i }).click()

  await expect(page).toHaveURL(/\/projects\/([a-zA-Z0-9-]+)$/)
  const projectId = page.url().split('/').pop() ?? ''

  await page.getByRole('button', { name: /run scan/i }).click()
  const dialog = page.getByRole('alertdialog')
  await expect(dialog).toBeVisible()
  await dialog.locator('input').fill(projectName)
  await dialog.getByRole('button', { name: /start|launch|confirm/i }).click()

  await expect(page).toHaveURL(/\/scans\/([a-zA-Z0-9-]+)$/)
  const jobId = page.url().split('/').pop() ?? ''
  await expect(page.getByText(/pipeline test succeeded.*0 findings/i).first()).toBeVisible({
    timeout: 25_000,
  })
  await expect(page.getByText('Completed', { exact: true }).first()).toBeVisible()

  const apiBase = process.env.E2E_API_BASE_URL ?? 'http://127.0.0.1:8000/api/v1'
  const audit = await page.request.get(`${apiBase}/audit-logs`, {
    params: { project_id: projectId, limit: 100 },
  })
  expect(audit.ok()).toBe(true)
  const { items } = await audit.json()
  for (const [action, target] of [
    ['project.create', projectId],
    ['scope.approve', projectId],
    ['scan.create', jobId],
    ['scan.completed', jobId],
  ]) {
    expect(items).toContainEqual(expect.objectContaining({ action, target, result: 'success' }))
  }

  await page.goto(`/findings?projectId=${projectId}`)
  await expect(page.getByRole('heading', { name: /findings/i }).first()).toBeVisible()
  await expect(page.getByText('No findings match current filters', { exact: true })).toBeVisible()
})
