import { expect, test } from '@playwright/test'

test('refresh on protected route keeps demo session and logout redirects to /login', async ({
  page,
}) => {
  await page.goto('/login')
  await page.getByLabel('Work Email').fill('elena.vance@aegis.internal')
  await page.getByLabel('Password', { exact: true }).fill('password123')
  await page.getByRole('button', { name: 'Sign In' }).click()
  await expect(page).toHaveURL(/\/dashboard/)

  // Refresh on protected route should keep session in demo mode
  await page.reload()
  await expect(page).toHaveURL(/\/dashboard/)
  await expect(page.getByRole('heading', { name: 'Security Operations Overview' })).toBeVisible()

  // Logout redirects to /login
  await page.getByRole('button', { name: 'User menu' }).click()
  await page.getByRole('menuitem', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login/)
})

test('developer role cannot access /ai-settings', async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('Work Email').fill('marcus.chen@aegis.internal')
  await page.getByLabel('Password', { exact: true }).fill('password123')
  await page.getByRole('button', { name: 'Sign In' }).click()
  await expect(page).toHaveURL(/\/dashboard/)

  // Sidebar should hide AI Settings
  await expect(page.getByRole('link', { name: 'AI Settings' })).toHaveCount(0)

  // Direct navigation to /ai-settings is blocked with 403
  await page.goto('/ai-settings')
  await expect(page.getByText('403 · Insufficient Role')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Access restricted' })).toBeVisible()
})

