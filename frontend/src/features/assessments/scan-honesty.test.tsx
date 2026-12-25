import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'

import { ExecutionModeBadge } from '@/components/shared/ExecutionModeBadge'
import { CleanupStatus, RecoveryNotice } from '@/features/assessments/LiveScanPage'
import { DashboardKpiRow } from '@/features/dashboard/components/DashboardKpiRow'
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

  it('keeps simulation and pipeline totals separate from real assessments', () => {
    const job: ScanJob = {
      id: 'local',
      projectId: 'fixture',
      depth: 'blackbox',
      profile: 'passive',
      execution_mode: 'simulation',
      status: 'completed',
      stage: 'completed',
      progress: 100,
      startedAt: '2026-12-22T00:00:00Z',
      finishedAt: '2026-12-22T00:00:01Z',
    }
    const html = renderToStaticMarkup(
      <DashboardKpiRow
        projects={[]}
        findings={null}
        scans={[
          job,
          { ...job, id: 'pipeline', execution_mode: 'orchestration_test' },
          { ...job, id: 'unsuccessful', status: 'failed' },
        ]}
      />,
    )
    expect(html).toContain('0 real completed · 1 pipeline test · 1 simulation')
    expect(html).toContain('Unavailable')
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

it('shows persistent cleanup failure separately and clears it after recovery', () => {
  const job = {
    cleanupStatus: 'pending' as const,
    cleanupAttempts: 3,
    last_error: 'private exception text',
  }
  const pending = renderToStaticMarkup(<CleanupStatus job={job} />)
  expect(pending).toContain('Cleanup still pending after 3 failed attempts')
  expect(pending).not.toContain('private exception text')
  const done = renderToStaticMarkup(<CleanupStatus job={{ ...job, cleanupStatus: 'completed' }} />)
  expect(done).toContain('Cleanup completed')
  expect(done).not.toContain('failed')
})

it('distinguishes held dispatch from interruption and unfinished cleanup', () => {
  const held = renderToStaticMarkup(
    <RecoveryNotice job={{ status: 'queued', stage: 'dispatch_review' }} />,
  )
  expect(held).toContain('held for manual review')
  const interrupted = renderToStaticMarkup(
    <>
      <RecoveryNotice job={{ status: 'failed', stage: 'stale_timeout' }} />
      <CleanupStatus job={{ cleanupStatus: 'pending' }} />
    </>,
  )
  expect(interrupted).toContain('Execution interrupted')
  expect(interrupted).toContain('Cleanup pending')
  expect(renderToStaticMarkup(<RecoveryNotice job={{ status: 'queued', stage: 'queued' }} />)).toBe('')
})
