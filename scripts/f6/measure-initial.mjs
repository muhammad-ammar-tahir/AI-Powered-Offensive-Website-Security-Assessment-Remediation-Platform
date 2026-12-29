// Run via measure-initial.sh. Measure cold, gzip-6 static response bodies, excluding API mocks.
import { createServer } from 'node:http'
import { existsSync, readFileSync } from 'node:fs'
import { extname } from 'node:path'
import { gzipSync } from 'node:zlib'
import { chromium, expect } from '@playwright/test'
import { build } from 'vite'

const modules = new Map()
await build({
  plugins: [
    {
      name: 'measure-route-modules',
      generateBundle(_, bundle) {
        for (const chunk of Object.values(bundle)) {
          if (chunk.type === 'chunk') modules.set('/' + chunk.fileName, chunk.modules)
        }
      },
    },
  ],
})
const types = {
  '.js': 'text/javascript',
  '.css': 'text/css',
  '.html': 'text/html',
  '.woff2': 'font/woff2',
  '.svg': 'image/svg+xml',
}
const server = createServer((req, res) => {
  const path = new URL(req.url, 'http://localhost').pathname
  const file = path.startsWith('/assets/') || path === '/favicon.svg' ? path : '/index.html'
  const type = types[extname(file)]
  if (!type || file.includes('..') || !existsSync('dist' + file)) return res.writeHead(404).end()
  const body = readFileSync('dist' + file)
  const compress = type !== 'font/woff2'
  res.writeHead(200, { 'Content-Type': type, ...(compress && { 'Content-Encoding': 'gzip' }) })
  res.end(compress ? gzipSync(body, { level: 6 }) : body)
})
const browser = await chromium.launch()
try {
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  const origin = 'http://127.0.0.1:' + server.address().port
  const project = '54d77786-c54d-41e8-9f36-b3aca56369ed'
  console.log('Chromium', browser.version())
  for (const route of ['login', 'dashboard', 'reports']) {
    const page = await browser.newPage({ serviceWorkers: 'block' })
    page.setDefaultTimeout(10000)
    const failures = []
    page.on('pageerror', () => failures.push('page error'))
    page.on('response', (r) => {
      if (r.status() >= 400 && !r.url().includes('/api/')) failures.push('asset error')
    })
    await page.route('**/*', (r) => {
      const u = new URL(r.request().url())
      if (u.origin !== origin) {
        failures.push('external request')
        return r.abort()
      }
      if (!u.pathname.startsWith('/api/v1/')) return r.continue()
      const path = u.pathname.slice(8)
      if (path === 'auth/me' && route !== 'login')
        return r.fulfill({
          json: {
            id: 'fixture',
            role: 'head',
            name: 'Local',
            email: 'local@example.invalid',
          },
        })
      if (path.startsWith('auth/')) return r.fulfill({ status: 401, json: {} })
      if (path === 'projects')
        return r.fulfill({
          json: [
            {
              id: project,
              name: 'Synthetic project',
              url: 'https://fixture.invalid',
              environment: 'staging',
              status: 'active',
              created_at: '2026-01-01T00:00:00Z',
            },
          ],
        })
      if (path === 'projects/' + project + '/reports/summary')
        return r.fulfill({
          json: { project_id: project, imports: 2, ready: 1, overdue: 0, review: 0 },
        })
      if (path === 'scans') return r.fulfill({ json: [] })
      if (path === 'findings') return r.fulfill({ status: 404, json: {} })
      if (path === 'capabilities')
        return r.fulfill({
          json: {
            local_only: true,
            network_testing: false,
            scan_jobs: false,
            external_ai: false,
          },
        })
      failures.push('unexpected API request')
      return r.abort()
    })
    await page.goto(origin + '/' + route)
    const ready =
      route === 'login'
        ? page.locator('#login-email')
        : route === 'dashboard'
          ? page.getByRole('table').getByText('Synthetic project')
          : page.getByRole('combobox', { name: 'Report project', exact: true })
    await expect(ready).toBeVisible()
    const control =
      route === 'dashboard' ? page.getByRole('combobox', { name: 'Evidence project' }) : ready
    await control.focus()
    await page.waitForLoadState('networkidle')
    await page.evaluate(() => document.fonts.ready)
    await expect(ready).toBeVisible()
    await expect(page).toHaveURL(origin + '/' + route)
    await expect(control).toBeFocused()
    const assets = await page.evaluate(() =>
      [...performance.getEntriesByType('navigation'), ...performance.getEntriesByType('resource')]
        .filter((r) => !r.name.includes('/api/') && !r.name.endsWith('favicon.svg'))
        .map((r) => [new URL(r.name).pathname, r.encodedBodySize]),
    )
    const js = assets.filter(([name]) => modules.has(name))
    const sum = (rows) => rows.reduce((total, [, bytes]) => total + bytes, 0)
    expect(js.length).toBeGreaterThan(0)
    expect(assets.every(([, bytes]) => bytes > 0)).toBe(true)
    console.log('COLD', route, 'static', sum(assets), 'js', sum(js), 'chunks', js.length)
    for (const [name, bytes] of js.sort((a, b) => b[1] - a[1])) {
      const sizes = {}
      for (const [id, mod] of Object.entries(modules.get(name))) {
        const pkg = id.split('node_modules/')[1]?.split('/')[0] || id.split('/').at(-1)
        sizes[pkg] = (sizes[pkg] || 0) + mod.renderedLength
      }
      console.log(
        'CHUNK',
        route,
        name,
        bytes,
        Object.entries(sizes)
          .sort((a, b) => b[1] - a[1])
          .slice(0, 6)
          .map(([k, v]) => k + '=' + v)
          .join(' '),
      )
    }
    const loaded = js.flatMap(([name]) => Object.keys(modules.get(name)))
    if (route !== 'reports') {
      expect(
        loaded.some((id) => /\/(recharts|features\/reports)\/|\/reports\.service\.ts$/.test(id)),
      ).toBe(false)
    }
    if (route === 'login') {
      expect(loaded.some((id) => id.endsWith('/AppShell.tsx'))).toBe(false)
    }
    if (route === 'dashboard') {
      await control.selectOption(project)
      await expect(page.getByText(/2 batches · 1 ready reports/)).toBeVisible()
      await expect(control).toBeFocused()
    }
    if (route === 'reports') {
      await page.reload()
      await expect(ready).toBeVisible()
    }
    expect(failures).toEqual([])
    await page.close()
  }
} finally {
  await browser.close()
  server.close()
}
