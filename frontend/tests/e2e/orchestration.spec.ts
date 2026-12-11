import { expect, test } from '@playwright/test'

const liveBaseUrl = process.env.E2E_LIVE_URL?.trim()
const isLive = Boolean(liveBaseUrl)

test('login -> register project -> approve scope -> deep+active config -> launch scan -> live monitoring -> findings', async ({
  page,
}) => {
  const baseUrl = liveBaseUrl ?? ''
  const projectName = `O7 Orchestration Target ${Date.now().toString(36)}`

  await page.goto(`${baseUrl}/login`)
  await expect(page.getByRole('heading', { name: 'Sign in to your workspace' })).toBeVisible()

  await page
    .getByLabel('Work Email')
    .fill(isLive ? 'head@local' : 'elena.vance@aegis.internal')
  await page
    .getByLabel('Password', { exact: true })
    .fill(isLive ? 'devpassword' : 'password123')
  await page.getByRole('button', { name: 'Sign In' }).click()

  await expect(page).toHaveURL(/\/dashboard/)

  await page.goto(`${baseUrl}/projects/new/details`)
  await page.getByLabel('Project Name').fill(projectName)
  await page.getByLabel('Target URL').fill('https://example.com')
  await page.getByRole('button', { name: 'Continue' }).click()

  await expect(page).toHaveURL(/\/projects\/new\/scope/)
  await page.locator('#scope-domain-input').fill('example.com')
  await page.getByRole('button', { name: /add domain/i }).click()
  await page.locator('#scope-cidr-input').fill('93.184.216.0/24')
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

  await expect(page).toHaveURL(/\/projects\/[a-zA-Z0-9-]+$/)

  await page.getByRole('button', { name: /run scan/i }).click()
  const dialog = page.getByRole('alertdialog')
  await expect(dialog).toBeVisible()
  await dialog.locator('input').fill(projectName)
  await dialog.getByRole('button', { name: /start|launch|confirm/i }).click()

  await expect(page).toHaveURL(/\/scans\/[a-zA-Z0-9-]+$/)

  if (isLive) {
    await expect(page.getByText(/\[placeholder\]/i).first()).toBeVisible({ timeout: 20_000 })
    await expect(page.getByText(/completed/i).first()).toBeVisible({ timeout: 20_000 })

    // Verify audit logs contain project.created, scope.approved, scan.started, scan.completed
    const apiBase = process.env.E2E_API_BASE_URL ?? 'http://127.0.0.1:8001/api/v1'
    const actions = await page.evaluate(async (baseUrl) => {
      const resp = await fetch(`${baseUrl}/audit-logs?limit=50`, { credentials: 'include' })
      const data = (await resp.json()) as { items: Array<{ action: string }> }
      return data.items.map((item) => item.action)
    }, apiBase)
    expect(actions).toContain('project.created')
    expect(actions).toContain('scope.approved')
    expect(actions).toContain('scan.started')
    expect(actions).toContain('scan.completed')
  }

  await page.goto(`${baseUrl}/findings`)
  await expect(page.getByRole('heading', { name: /findings/i })).toBeVisible()
})
