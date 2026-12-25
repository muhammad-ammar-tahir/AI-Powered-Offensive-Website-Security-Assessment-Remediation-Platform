import { execFile, spawn } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { once } from 'node:events'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { promisify } from 'node:util'
import { createInterface } from 'node:readline'
import { expect, test } from '@playwright/test'

for (const suffix of ['', '/api/v1/']) {
  test(`socket replay with delayed HTTP and ${suffix || 'origin'} base`, async ({ page }) => {
    test.setTimeout(120_000) // Allow a cold production build before the timed navigation.
    const jobId = randomUUID()
    const message = `Socket delivery ${jobId}`
    const outDir = await mkdtemp(join(tmpdir(), 'ws-delivery-'))
    const fixture = spawn(
      resolve('../backend/.venv/bin/python'),
      ['tests/e2e/fixtures/ws_delivery.py', jobId],
      { stdio: ['pipe', 'pipe', 'inherit'] },
    )
    const exited = once(fixture, 'exit')
    try {
      const lines = createInterface({ input: fixture.stdout })
      const [port] = await Promise.race([
        once(lines, 'line'),
        exited.then(() => {
          throw new Error('Socket fixture exited before listening')
        }),
      ])
      await promisify(execFile)('node_modules/.bin/vite', ['build', '--outDir', outDir], {
        env: {
          ...process.env,
          VITE_DEMO_MODE: 'false',
          VITE_WS_DEBUG: 'true',
          VITE_API_BASE_URL: '/api/v1',
          VITE_WS_URL: `ws://127.0.0.1:${port}${suffix}`,
        },
      })
      const { preview } = await import('vite')
      const app = await preview({
        build: { outDir },
        preview: { host: '127.0.0.1', port: 0 },
      })
      try {
        const base = app.resolvedUrls!.local[0]
        await page.route('**/api/v1/auth/me', (route) =>
          route.fulfill({
            json: { id: 'fixture', name: 'Fixture', email: 'fixture@example.test', role: 'head' },
          }),
        )
        const sockets: string[] = []
        page.on('websocket', (socket) => sockets.push(new URL(socket.url()).pathname))
        let detailRequested = false
        let detailFinished = false
        const controller = new AbortController()
        try {
          await page.route('**/api/v1/scans/**', async (route) => {
            if (new URL(route.request().url()).pathname === `/api/v1/scans/${jobId}`) {
              detailRequested = true
              const { setTimeout } = await import('node:timers/promises')
              await setTimeout(30_000, undefined, { signal: controller.signal }).catch(() => {})
              detailFinished = true
            }
            await route.abort()
          })
          await page.addInitScript(() => {
            const connections: WebSocket[] = []
            window.WebSocket = class extends WebSocket {
              constructor(...args: ConstructorParameters<typeof WebSocket>) {
                super(...args)
                connections.push(this)
              }
            }
            Object.defineProperty(window, '__listenersReleased', {
              get: () =>
                connections.length === 2 &&
                connections.every(
                  (socket) =>
                    !socket.onopen && !socket.onmessage && !socket.onerror && !socket.onclose,
                ),
            })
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
          await page.addInitScript((expected) => {
            const observer = new MutationObserver(() => {
              if (document.body?.innerText.includes(expected)) {
                performance.mark('reconnected-log')
                observer.disconnect()
              }
            })
            observer.observe(document, { childList: true, subtree: true, characterData: true })
          }, `Reconnected ${jobId}`)
          await page.goto(new URL(`/scans/${jobId}`, base).href, { waitUntil: 'commit' })
          await expect(page.getByText(message, { exact: true })).toBeVisible({ timeout: 5000 })
          const elapsed = await page.evaluate(
            () => performance.getEntriesByName('first-socket-log')[0].startTime,
          )
          expect(elapsed).toBeLessThan(5000)
          expect(detailRequested).toBe(true)
          expect(await page.evaluate(() => window.__wsState)).toBe(1)
          expect(
            Number(await page.getByTestId('ws-event-count').innerText()),
          ).toBeGreaterThanOrEqual(1)
          expect(detailFinished).toBe(false)
          const restart = await page.evaluate(() => performance.now())
          fixture.stdin.write('restart\n')
          await expect(page.getByText(`Reconnected ${jobId}`, { exact: true })).toBeVisible()
          const replay = await page.evaluate(
            () => performance.getEntriesByName('reconnected-log')[0].startTime,
          )
          console.log(
            `O6 first ${elapsed.toFixed(1)} ms reconnect ${(replay - restart).toFixed(1)} ms`,
          )
          expect(detailFinished).toBe(false)
          await expect(page.getByText(message, { exact: true })).toHaveCount(1)
          await expect(page.getByTestId('ws-event-count')).toHaveText('2')
          fixture.stdin.write('revoke\n')
          await expect.poll(() => page.evaluate(() => window.__wsState)).toBe(3)
          // Observe past the first retry deadline after an authorization close.
          await page.waitForTimeout(1250)
          expect(await page.evaluate(() => Reflect.get(window, '__listenersReleased'))).toBe(true)
          expect(sockets).toEqual(Array(2).fill(`/api/v1/ws/scans/${jobId}`))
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
}
