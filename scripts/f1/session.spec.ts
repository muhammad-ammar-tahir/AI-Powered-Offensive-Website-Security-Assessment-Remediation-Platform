import { randomUUID } from 'node:crypto'
import { expect, test, type Page } from '@playwright/test'

const origin = 'http://127.0.0.1:4174'
const dashboard = 'Security Operations Overview'
const login = 'Sign in to your workspace'

async function session(page: Page) {
  const csrf = randomUUID()
  const rotated = randomUUID()
  const user = {
    id: randomUUID(),
    name: 'Session fixture',
    role: 'head',
    email: 'test@example.test',
  }
  await page.context().addCookies([{ name: 'csrf', value: csrf, url: origin }])
  const state = {
    ownedProjects: false,
    me: 0,
    refresh: 0,
    logout: 0,
    signedIn: true,
    offline: false,
    csrfOK: true,
    expire: false,
    refreshStatus: 200,
    refreshRole: user.role,
    replayStatus: 200,
    delayed: false,
    waitForMe: Promise.resolve(),
    reads: new Map<string, number>(),
  }
  let release!: () => void
  const allRequested = new Promise<void>((resolve) => {
    release = resolve
  })
  let releaseLate!: () => void
  const replayStarted = new Promise<void>((resolve) => {
    releaseLate = resolve
  })
  await page.route('**/*', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.origin !== origin) return route.abort()
    if (!url.pathname.startsWith('/api/v1/')) return route.continue()
    const path = url.pathname.slice('/api/v1/'.length)
    const reply = (json: unknown, status = 200) => route.fulfill({ json, status })
    if (path === 'auth/me') {
      state.me++
      await state.waitForMe
      if (state.offline) return route.abort('internetdisconnected')
      return state.signedIn ? reply(user) : reply({}, 401)
    }
    if (path === 'auth/login') {
      state.signedIn = true
      user.id = randomUUID()
      if (state.ownedProjects) user.role = 'developer'
      return reply(user)
    }
    if (path === 'auth/logout' || path === 'auth/refresh') {
      state.csrfOK &&=
        request.method() === 'POST' &&
        request.headers()['x-csrf-token'] === (state.refresh ? rotated : csrf)
      if (path === 'auth/logout') {
        state.logout++
        state.signedIn = false
        return reply({})
      }
      state.refresh++
      return route.fulfill({
        status: state.refreshStatus,
        json: state.refreshStatus === 200 ? { ...user, role: state.refreshRole } : {},
        headers: { 'set-cookie': 'csrf=' + rotated + '; Path=/; SameSite=Lax' },
      })
    }
    if (!['projects', 'scans', 'findings'].includes(path)) return reply({}, 404)
    const count = (state.reads.get(path) ?? 0) + 1
    state.reads.set(path, count)
    if (state.expire && count === 1) {
      if (state.reads.size === 3) release()
      await allRequested
      if (state.delayed && path === 'findings') await replayStarted
      return reply({}, 401)
    }
    releaseLate()
    if (path === 'projects' && state.replayStatus !== 200) {
      return reply({ detail: 'Fixture denies this resource' }, state.replayStatus)
    }
    if (state.ownedProjects && path === 'projects') {
      return reply([{
        id: state.logout ? '54d77786-c54d-41e8-9f36-b3aca56369ed' : '78e1b55f-8384-4313-adbc-d3a23658bcc5',
        owner_id: user.id, name: state.logout ? 'Second owner only' : 'First owner only',
        url: 'https://fixture.invalid', environment: 'staging', status: 'active',
        created_at: '2026-01-01T00:00:00Z',
      }])
    }
    return reply([])
  })
  return state
}

test('protected reload waits for exactly one identity check per load', async ({ page }) => {
  const state = await session(page)
  await page.goto('/projects')
  await expect(page.getByText('No matching projects')).toBeVisible()
  let resume!: () => void
  state.waitForMe = new Promise((resolve) => {
    resume = resolve
  })
  await page.reload()
  await expect(page.getByText('Verifying session…')).toBeVisible()
  await expect(page).toHaveURL(/\/projects$/)
  expect(state.me).toBe(2)
  resume()
  await expect(page.getByText('No matching projects')).toBeVisible()
  expect([state.me, state.refresh]).toEqual([2, 0])
})

test('anonymous startup never rotates a session', async ({ page }) => {
  const state = await session(page)
  state.signedIn = false
  await page.goto('/projects')
  await expect(page.getByRole('heading', { name: login })).toBeVisible()
  expect([state.me, state.refresh, state.reads.size]).toEqual([1, 0, 0])
})

test('offline startup retains the protected URL and supports Retry', async ({ page }) => {
  const state = await session(page)
  state.offline = true
  await page.goto('/projects')
  await expect(page.getByRole('heading', { name: 'Cannot reach the server' })).toBeVisible()
  await expect(page).toHaveURL(/\/projects$/)
  state.offline = false
  await page.getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByText('No matching projects')).toBeVisible()
  expect([state.me, state.refresh]).toEqual([2, 0])
})

test('overlapping and late 401s share one refresh and use rotated CSRF on logout', async ({
  page,
}) => {
  const state = await session(page)
  state.expire = state.delayed = true
  await page.goto('/projects')
  await expect(page.getByText('No matching projects')).toBeVisible()
  expect([...state.reads.values()]).toEqual([2, 2, 2])
  await page.getByRole('button', { name: 'User menu' }).click()
  await page.getByRole('menuitem', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)
  expect([state.me, state.refresh, state.logout, state.csrfOK]).toEqual([1, 1, 1, true])
})

for (const failure of ['refresh', 'replay']) {
  test(failure + ' 401 ends the session once without a loop', async ({ page }) => {
    const state = await session(page)
    state.expire = true
    if (failure === 'refresh') state.refreshStatus = 401
    else state.replayStatus = 401
    await page.goto('/projects')
    await expect(page.getByRole('heading', { name: login })).toBeVisible()
    await expect(page).toHaveURL(/\/login$/)
    expect([state.me, state.refresh]).toEqual([1, 1])
    expect(Math.max(...state.reads.values())).toBe(failure === 'refresh' ? 1 : 2)
  })
}

test('a forbidden replay preserves the authenticated shell', async ({ page }) => {
  const state = await session(page)
  state.expire = true
  state.replayStatus = 403
  await page.goto('/projects')
  await expect(page.getByText('Failed to load projects')).toBeVisible()
  await expect(page.getByRole('button', { name: 'User menu' })).toBeVisible()
  expect([state.me, state.refresh, state.reads.get('projects')]).toEqual([1, 1, 2])
})

test('logout and Back cannot reuse a user or cached project data', async ({ page }) => {
  const state = await session(page)
  await page.goto('/dashboard')
  await expect(page.getByRole('heading', { name: dashboard })).toBeVisible()
  await page.getByRole('link', { name: 'Projects', exact: true }).click()
  await expect(page.getByText('No matching projects')).toBeVisible()
  const before = state.reads.get('projects')!
  await page.getByRole('button', { name: 'User menu' }).click()
  await page.getByRole('menuitem', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await page.goBack()
  await expect(page.getByRole('heading', { name: login })).toBeVisible()
  await expect(page).toHaveURL(/\/login$/)
  expect([state.me, state.refresh, state.logout]).toEqual([1, 0, 1])
  const password = randomUUID()
  await page.locator('#login-email').fill('other@example.test')
  await page.locator('#login-password').fill(password)
  await page.getByRole('button', { name: 'Sign In' }).click()
  await expect(page.getByRole('heading', { name: dashboard })).toBeVisible()
  await expect.poll(() => state.reads.get('projects')).toBe(before + 1)
  const stored = await page.evaluate(
    (secret) =>
      [localStorage, sessionStorage].some((store) => JSON.stringify(store).includes(secret)),
    password,
  )
  expect(stored).toBe(false)
})

test('refresh outage keeps the session and requires explicit retry', async ({ page }) => {
  const state = await session(page)
  state.expire = true
  state.refreshStatus = 503
  await page.goto('/projects')
  await expect(page.getByText('Failed to load projects')).toBeVisible()
  await expect(page.getByRole('button', { name: 'User menu' })).toBeVisible()
  expect([state.me, state.refresh]).toEqual([1, 1])
  await page.getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByText('No matching projects')).toBeVisible()
  expect([state.me, state.refresh]).toEqual([1, 1])
})

test('a demotion returned by refresh removes head-only navigation', async ({ page }) => {
  const state = await session(page)
  state.expire = true
  state.refreshRole = 'developer'
  await page.goto('/projects')
  await expect(page.getByText('No matching projects')).toBeVisible()
  await expect(page.getByRole('link', { name: 'AI Settings' })).toHaveCount(0)
  await expect(page.getByRole('link', { name: 'Audit Logs' })).toHaveCount(0)
  await expect(page.getByText('Developer', { exact: true }).first()).toBeVisible()
  expect([state.me, state.refresh]).toEqual([1, 1])
})

test('workspace switches owners after logout and Back and limits developer routes', async ({
  page,
}) => {
  const state = await session(page)
  state.ownedProjects = true
  await page.goto('/dashboard')
  await page.getByRole('link', { name: 'Projects', exact: true }).click()
  await expect(page.getByText('First owner only').first()).toBeVisible()
  await page.keyboard.press('Control+k')
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByText('First owner only')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await page.getByRole('button', { name: 'User menu' }).click()
  await page.getByRole('menuitem', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await page.goBack()
  await expect(page.getByRole('heading', { name: login })).toBeVisible()
  await expect(page.locator('body')).not.toContainText('First owner only')
  await page.locator('#login-email').fill('other@example.test')
  await page.locator('#login-password').fill(randomUUID())
  await page.getByRole('button', { name: 'Sign In' }).click()
  await expect(page.getByRole('heading', { name: dashboard })).toBeVisible()
  await page.keyboard.press('Control+k')
  await expect(dialog.getByText('Second owner only')).toBeVisible()
  await expect(page.locator('body')).not.toContainText('First owner only')
  await expect(dialog.getByRole('link', { name: /Audit Logs|AI Settings/ })).toHaveCount(0)
  for (const path of ['/audit-logs', '/ai-settings']) {
    await page.goto(path)
    await expect(page.getByRole('heading', { name: 'Access restricted' })).toBeVisible()
  }
})
