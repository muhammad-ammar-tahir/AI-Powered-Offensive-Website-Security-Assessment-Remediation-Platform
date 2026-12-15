import { expect, test } from '@playwright/test'

test('demo orchestration: login -> register project -> approve scope -> deep+active config -> launch scan -> findings', async ({
  page,
}) => {
  const projectName = `O7 Demo Target ${Date.now().toString(36)}`

  await page.goto('/login')
  await expect(page.getByRole('heading', { name: 'Sign in to your workspace' })).toBeVisible()

  await page.getByLabel('Work Email').fill('elena.vance@aegis.internal')
  await page.getByLabel('Password', { exact: true }).fill('password123')
  await page.getByRole('button', { name: 'Sign In' }).click()

  await expect(page).toHaveURL(/\/dashboard/)

  await page.goto('/projects/new/details')
  await page.getByLabel('Project Name').fill(projectName)
  await page.getByLabel('Target URL').fill('https://payments.example.internal')
  await page.getByRole('button', { name: 'Continue' }).click()

  await expect(page).toHaveURL(/\/projects\/new\/scope/)
  await page.locator('#scope-domain-input').fill('payments.example.internal')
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

  await page.goto('/findings')
  await expect(page.getByRole('heading', { name: /findings/i })).toBeVisible()
})

