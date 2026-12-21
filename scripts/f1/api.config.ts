import base from './playwright.config'
import { defineConfig } from '@playwright/test'
export default defineConfig({
  ...base,
  testDir: './tests/e2e',
  projects: [
    {
      name: 'mock-api',
      testMatch: [
        'api-smoke.spec.ts',
        'assessment-settings.spec.ts',
        'session.spec.ts',
        'live-data.spec.ts',
      ],
    },
  ],
  use: { ...base.use, baseURL: 'http://127.0.0.1:4174' },
  webServer: {
    command: 'npm run preview -- --host 127.0.0.1 --port 4174 --strictPort',
    url: 'http://127.0.0.1:4174',
    reuseExistingServer: false,
  },
})
