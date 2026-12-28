// Copy to tests/e2e/demo in the disposable frontend after baseline discovery.
import { randomUUID } from 'node:crypto'
import { expect, test } from '@playwright/test'

test.use({ viewport: { width: 375, height: 812 } })

test('keyboard login, error recovery and direct wizard navigation at 375px', async ({
  page,
  browser,
  browserName,
}) => {
  test.setTimeout(90000)
  console.log(browserName, browser.version())
  await page.route('**/*', (route) => {
    const url = new URL(route.request().url())
    return url.origin === 'http://127.0.0.1:4173' && !url.pathname.startsWith('/api/')
      ? route.continue()
      : route.abort()
  })
  const checkWidth = async (label: string) => {
    const widths = await page.evaluate(() => {
      const root = document.documentElement
      const main = document.querySelector('main') ?? root
      return [root.scrollWidth - root.clientWidth, main.scrollWidth - main.clientWidth]
    })
    console.log(label, 'overflow px', ...widths)
    expect.soft(widths, label).toEqual([0, 0])
  }
  await page.goto('/login')
  await expect(page.getByText('DEMO', { exact: true })).toBeVisible()
  await checkWidth('login')
  const email = page.getByLabel('Work Email')
  const password = page.getByLabel('Password', { exact: true })
  await page.keyboard.press('Tab')
  await expect(email).toBeFocused()
  await page.keyboard.type('invalid')
  await page.keyboard.press('Tab')
  await expect(password).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByText('Enter a valid work email address')).toBeVisible()
  await expect(page.getByText('Password must be at least 8 characters')).toBeVisible()
  await expect(email).toHaveAttribute('aria-invalid', 'true')
  await expect(email).toBeFocused()
  await page.keyboard.press('Control+a')
  await page.keyboard.type('review@example.test')
  await page.keyboard.press('Tab')
  await page.keyboard.type(randomUUID())
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Security Operations Overview' })).toBeVisible()
  await page.getByLabel('Key security metrics').waitFor()
  await expect(page.locator('.recharts-pie-sector').first()).toBeVisible()
  await expect(page.getByText('Loading chart…')).toHaveCount(0)
  await checkWidth('dashboard')
  for (const [index, step] of ['details', 'scope', 'config', 'review', 'unknown'].entries()) {
    await page.goto('/projects/new/' + step)
    const number = step === 'unknown' ? 1 : index + 1
    await expect(page.getByText('Step ' + number + ' of 4')).toBeVisible({ timeout: 15000 })
    await checkWidth(step)
    if (step === 'review') {
      await expect(
        page.getByRole('button', { name: /approve scope & create project/i }),
      ).toBeDisabled()
    }
  }
  await expect(page).toHaveURL(/\/projects\/new\/details$/)
  const name = page.getByLabel('Project Name')
  await name.focus()
  await page.keyboard.type('x')
  await page.keyboard.press('Tab')
  await expect(page.getByLabel('Target URL')).toBeFocused()
  await page.keyboard.type('invalid')
  await expect(page.getByText('Project name must be at least 3 characters')).toBeVisible()
  await expect(page.getByText('Enter a valid URL including protocol')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Continue' })).toBeDisabled()
})
