import fs from 'node:fs'
import { defineConfig } from '@playwright/test'

const chromiumPath =
  process.env.CHROMIUM_PATH?.trim() ||
  (fs.existsSync('/usr/bin/chromium') ? '/usr/bin/chromium' : undefined)

export default defineConfig({
  testDir: './tests/e2e',
  timeout: 30_000,
  use: {
    baseURL: 'http://127.0.0.1:4173',
    headless: true,
    launchOptions: chromiumPath ? { executablePath: chromiumPath } : undefined,
  },
  projects: [
    {
      name: 'ws-delivery',
      testMatch: 'ws-delivery.spec.ts',
    },
    {
      name: 'demo',
      testDir: './tests/e2e/demo',
    },
    {
      name: 'integration',
      testDir: './tests/e2e/integration',
      use: {
        baseURL: process.env.E2E_LIVE_URL?.trim() || 'http://127.0.0.1:5173',
      },
    },
  ],
  webServer: process.env.E2E_LIVE_URL
    ? undefined
    : {
        command: 'VITE_DEMO_MODE=true npm run dev -- --port 4173 --host 127.0.0.1',
        url: 'http://127.0.0.1:4173',
        reuseExistingServer: !process.env.CI,
        timeout: 30_000,
      },
})
