import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiClient } from '@/lib/api-client'
import { AssessmentConfigSchema } from '@/lib/zod-schemas'
import { projectsService } from '@/services/projects.service'
import { scansService } from '@/services/scans.service'

vi.mock('@/lib/api-client', () => ({
  apiClient: {
    post: vi.fn(),
    put: vi.fn(),
    get: vi.fn(),
    delete: vi.fn(),
  },
}))

vi.mock('@/mocks/demo-data', () => ({
  isDemo: false,
  DEMO_PROJECTS: [],
  DEMO_SCOPES: {},
  DEMO_ASSESSMENT_CONFIGS: {},
  DEMO_SCAN_JOBS: [],
  DEMO_SCAN_EVENTS: [],
  DEMO_SCAN_ARTIFACTS: [],
}))

describe('Assessment configuration persistence & scan launch payload', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('validates AssessmentConfigSchema and forwards assessment_config to createProject and startScan', async () => {
    const config = {
      depth: 'deep' as const,
      profile: 'active' as const,
      modules: ['nmap', 'httpx', 'nuclei'],
      concurrency: 8,
      durationSeconds: 5400,
      rateLimit: 50,
    }

    const parsed = AssessmentConfigSchema.safeParse(config)
    expect(parsed.success).toBe(true)
    if (!parsed.success) return

    const postMock = vi.mocked(apiClient.post)
    postMock
      .mockResolvedValueOnce({
        data: {
          id: 'prj-900',
          name: 'Edge Gateway',
          url: 'https://edge.example.internal',
          environment: 'production',
          owner: 'Security Operations',
          status: 'pending_scope',
          scopeSummary: 'edge.example.internal',
          createdAt: '2026-12-10T10:00:00Z',
          lastScanAt: null,
        },
      })
      .mockResolvedValueOnce({
        data: {
          id: 'scn-900',
          projectId: 'prj-900',
          depth: 'deep',
          profile: 'active',
          status: 'queued',
          stage: 'Provisioning',
          startedAt: '2026-12-10T10:01:00Z',
          finishedAt: null,
          progress: 0,
        },
      })

    const putMock = vi.spyOn(apiClient, 'put').mockResolvedValueOnce({
      data: config,
    })

    const createdProject = await projectsService.create({
      name: 'Edge Gateway',
      url: 'https://edge.example.internal',
      owner: 'Security Operations',
      environment: 'production',
      description: 'Auth edge',
      assessmentConfig: parsed.data,
    })

    await projectsService.saveScanConfig(createdProject.id, parsed.data)

    expect(postMock).toHaveBeenNthCalledWith(
      1,
      '/projects',
      expect.objectContaining({
        name: 'Edge Gateway',
        url: 'https://edge.example.internal',
        environment: 'production',
      }),
    )

    expect(putMock).toHaveBeenCalledWith(`/projects/${createdProject.id}/scan-config`, config)

    const scanJob = await scansService.start({
      projectId: createdProject.id,
      acknowledgeRisk: true,
      assessmentConfig: parsed.data,
    })

    expect(postMock).toHaveBeenNthCalledWith(
      2,
      '/projects/prj-900/scans',
      { ...config, acknowledgeRisk: true, execution_mode: 'orchestration_test' },
      { headers: { 'X-Confirm-Risky': 'yes' } },
    )
    expect(scanJob.depth).toBe('deep')
    expect(scanJob.profile).toBe('active')
  })

  it.each([
    ['deep', 'passive'],
    ['blackbox', 'active'],
  ] as const)('requires explicit consent for %s / %s without posting', async (depth, profile) => {
    const assessmentConfig = {
      depth,
      profile,
      modules: ['httpx'],
      concurrency: 2,
      durationSeconds: 600,
      rateLimit: 10,
    }
    await expect(
      scansService.start({ projectId: 'fixture', assessmentConfig }),
    ).rejects.toMatchObject({ status: 422 })
    expect(apiClient.post).not.toHaveBeenCalled()
  })

  it('rejects invalid AssessmentConfigSchema payloads', () => {
    const invalid = AssessmentConfigSchema.safeParse({
      depth: 'deep',
      profile: 'active',
      modules: [],
      concurrency: 0,
      durationSeconds: 60,
      rateLimit: 500,
    })
    expect(invalid.success).toBe(false)
  })
})
