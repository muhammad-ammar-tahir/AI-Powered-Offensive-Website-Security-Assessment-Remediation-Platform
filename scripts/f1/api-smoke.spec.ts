import { expect, test } from '@playwright/test'
import { randomUUID } from 'node:crypto'

test('API mode redirects anonymous users, logs in and denies developer-only escalation', async ({ page }) => {
  const user = { id: randomUUID(), name: 'Fixture Developer', email: 'fixture@example.test', role: 'developer' }
  let signedIn = false
  let checkedSession = false
  await page.route('**/*', async route => {
    const url = new URL(route.request().url())
    if (url.origin !== 'http://127.0.0.1:4174') return route.abort()
    if (!url.pathname.startsWith('/api/')) return route.continue()
    switch (url.pathname) {
      case '/api/v1/auth/me':
        checkedSession = true
        return signedIn ? route.fulfill({ json: user }) : route.fulfill({ status: 401, json: {} })
      case '/api/v1/auth/login':
        if (route.request().method() !== 'POST') return route.abort()
        signedIn = true
        return route.fulfill({ json: user })
      case '/api/v1/projects':
      case '/api/v1/scans':
        return route.fulfill({ json: { items: [], total: 0 } })
      default:
        return route.fulfill({ status: 404, json: {} })
    }
  })
  await page.goto('/dashboard')
  await expect(page).toHaveURL(/\/login$/)
  expect(checkedSession).toBe(true)
  await page.locator('#login-email').fill(user.email)
  await page.locator('#login-password').fill(randomUUID())
  await page.getByRole('button', { name: 'Sign In' }).click()
  await expect(page).toHaveURL(/\/dashboard$/)
  expect(signedIn).toBe(true)
  await expect(page.getByRole('heading', { name: 'Security Operations Overview' })).toBeVisible()
  await page.goto('/audit-logs')
  await expect(page.getByText('403 · Insufficient Role')).toBeVisible()
})
