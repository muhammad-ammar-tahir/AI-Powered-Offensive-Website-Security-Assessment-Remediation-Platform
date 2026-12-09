import { expect, test } from '@playwright/test'

test('login -> dashboard -> register wizard step 1 -> step 2 scope validation', async ({
  page,
}) => {
  await page.goto('/login')
  await expect(page.getByRole('heading', { name: 'Sign in to your workspace' })).toBeVisible()

  await page.getByLabel('Work Email').fill('elena.vance@aegis.internal')
  await page.getByLabel('Password', { exact: true }).fill('password123')
  await page.getByRole('button', { name: 'Sign In' }).click()

  await expect(page).toHaveURL(/\/dashboard/)
  await expect(page.getByRole('heading', { name: 'Security Operations Overview' })).toBeVisible()

  await page.getByRole('link', { name: 'New Assessment' }).click()
  await expect(page).toHaveURL(/\/projects\/new\/details/)

  await page.getByLabel('Project Name').fill('Edge Payments Gateway')
  await page.getByLabel('Target URL').fill('https://payments.example.internal')

  await page.getByRole('button', { name: 'Continue' }).click()
  await expect(page).toHaveURL(/\/projects\/new\/scope/)
  await expect(page.getByText('Scope Validation')).toBeVisible()
  await expect(page.getByText('DNS resolves')).toBeVisible()

  await page.getByRole('link', { name: 'Findings' }).click()
  await expect(page).toHaveURL(/\/findings/)
  await expect(page.getByRole('heading', { name: 'Findings' })).toBeVisible()
})

test('unauthenticated user is redirected to /login by ProtectedRoute', async ({ page }) => {
  await page.goto('/dashboard')
  await expect(page).toHaveURL(/\/login/)
  await expect(page.getByRole('heading', { name: 'Sign in to your workspace' })).toBeVisible()
})
