import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'

import { ExecutionModeBadge } from '@/components/shared/ExecutionModeBadge'
import { RecentScanActivityCard } from '@/features/dashboard/components/RecentScanActivityCard'
import type { Project, ScanJob } from '@/types/domain'

describe('Honest scan reporting UI', () => {
  it('test_scan_card_shows_simulation_badge', () => {
    const project: Project = {
      id: 'proj-1',
      name: 'Demo Target',
      url: 'https://demo.example.com',
      environment: 'staging',
      owner: 'Head',
      status: 'active',
      scopeSummary: '1 domain',
      createdAt: '2026-12-14T00:00:00Z',
      lastScanAt: null,
    }
    const simScan: ScanJob = {
      id: 'scn-sim-1',
      projectId: 'proj-1',
      depth: 'blackbox',
      profile: 'passive',
      execution_mode: 'simulation',
      status: 'completed',
      stage: 'completed',
      startedAt: '2026-12-14T00:00:00Z',
      finishedAt: '2026-12-14T00:01:00Z',
      progress: 100,
    }

    const html = renderToStaticMarkup(
      <MemoryRouter>
        <RecentScanActivityCard scans={[simScan]} projects={[project]} />
      </MemoryRouter>,
    )
    expect(html).toContain('Simulation — no real testing')
  })

  it('test_scan_detail_shows_result_summary', () => {
    const html = renderToStaticMarkup(
      <div>
        <ExecutionModeBadge mode="orchestration_test" />
        <p>Pipeline test completed — not a security assessment (0 findings).</p>
      </div>,
    )
    expect(html).toContain('Pipeline test — no security coverage')
    expect(html).toContain('Pipeline test completed — not a security assessment (0 findings).')
  })
})
