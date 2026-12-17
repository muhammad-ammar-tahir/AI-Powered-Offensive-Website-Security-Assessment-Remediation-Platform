import { execFile, spawn } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { once } from 'node:events'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { promisify } from 'node:util'
import { createInterface } from 'node:readline'
import { expect, test } from '@playwright/test'

test('renders a socket-only log while job HTTP is delayed', async ({ page }) => {
  test.setTimeout(120_000) // Allow a cold production build before the timed navigation.
  const jobId = randomUUID()
  const message = `Socket delivery ${jobId}`
  const outDir = await mkdtemp(join(tmpdir(), 'ws-delivery-'))
  const fixture = spawn(resolve('../backend/.venv/bin/python'), ['tests/e2e/fixtures/ws_delivery.py', jobId],
    { stdio: ['ignore', 'pipe', 'inherit'] })
  const exited = once(fixture, 'exit')
  try {
    const lines = createInterface({ input: fixture.stdout })
    const [port] = await Promise.race([
      once(lines, 'line'),
      exited.then(() => { throw new Error('Socket fixture exited before listening') }),
    ])
    await promisify(execFile)('node_modules/.bin/vite', ['build', '--outDir', outDir], {
      env: {
        ...process.env,
        VITE_DEMO_MODE: 'false',
        VITE_WS_DEBUG: 'true',
        VITE_API_BASE_URL: '/api/v1',
        VITE_WS_URL: `ws://127.0.0.1:${port}`,
      },
    })
    const { preview } = await import('vite')
    const app = await preview({
      build: { outDir },
      preview: { host: '127.0.0.1', port: 0 },
    })
    try {
      const base = app.resolvedUrls!.local[0]
      await page.route('**/api/v1/auth/me', route => route.fulfill({
        json: { id: 'fixture', name: 'Fixture', email: 'fixture@example.test', role: 'head' },
      }))
      let detailRequested = false
      const controller = new AbortController()
      try {
        await page.route('**/api/v1/scans/**', async route => {
          if (new URL(route.request().url()).pathname === `/api/v1/scans/${jobId}`) {
            detailRequested = true
            const { setTimeout } = await import('node:timers/promises')
            await setTimeout(30_000, undefined, { signal: controller.signal }).catch(() => {})
          }
          await route.abort()
        })
        await page.addInitScript((expected) => {
          const observer = new MutationObserver(() => {
            if (document.body?.innerText.includes(expected)) {
              performance.mark('first-socket-log')
              observer.disconnect()
            }
          })
          observer.observe(document, { childList: true, subtree: true, characterData: true })
        }, message)
        await page.goto(new URL(`/scans/${jobId}`, base).href, { waitUntil: 'commit' })
        await expect(page.getByText(message, { exact: true })).toBeVisible({ timeout: 5000 })
        const elapsed = await page.evaluate(
          () => performance.getEntriesByName('first-socket-log')[0].startTime,
        )
        expect(elapsed).toBeLessThan(5000)
        expect(detailRequested).toBe(true)
        expect(await page.evaluate(() => window.__wsState)).toBe(1)
        expect(Number(await page.getByTestId('ws-event-count').innerText())).toBeGreaterThanOrEqual(1)
      } finally {
        controller.abort()
        await page.close()
      }
    } finally {
      await app.close()
    }
  } finally {
    fixture.kill()
    await exited
    await rm(outDir, { recursive: true, force: true })
  }
})
