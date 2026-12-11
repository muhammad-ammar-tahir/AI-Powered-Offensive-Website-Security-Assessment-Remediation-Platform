import { describe, expect, it, vi } from 'vitest'

import { aiService } from '@/services/ai.service'
import { auditService } from '@/services/audit.service'
import { authService } from '@/services/auth.service'
import { findingsService } from '@/services/findings.service'
import { projectsService } from '@/services/projects.service'
import { reportsService } from '@/services/reports.service'
import { scansService } from '@/services/scans.service'

vi.mock('@/mocks/demo-data', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/mocks/demo-data')>()
  return { ...actual, isDemo: true }
})

describe('Demo mode _demo flag across all services', () => {
  it('attaches _demo: true on top-level returned data in demo mode', async () => {
    const loginRes = await authService.login({
      email: 'elena.vance@aegis.internal',
      password: 'password123',
      rememberDevice: false,
    })
    expect((loginRes as { _demo?: boolean })._demo).toBe(true)

    const projects = await projectsService.list()
    expect((projects as unknown as { _demo?: boolean })._demo).toBe(true)

    const scans = await scansService.list()
    expect((scans as unknown as { _demo?: boolean })._demo).toBe(true)

    const findings = await findingsService.list()
    expect((findings as unknown as { _demo?: boolean })._demo).toBe(true)

    const reports = await reportsService.list()
    expect((reports as unknown as { _demo?: boolean })._demo).toBe(true)

    const aiConfig = await aiService.getConfig()
    expect((aiConfig as unknown as { _demo?: boolean })._demo).toBe(true)

    const logs = await auditService.list()
    expect((logs as unknown as { _demo?: boolean })._demo).toBe(true)
  })
})

