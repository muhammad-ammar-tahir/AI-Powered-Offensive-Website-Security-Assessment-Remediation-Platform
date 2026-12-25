import { AlertOctagon, FolderKanban, Radar, ShieldAlert, type LucideIcon } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { Card, CardContent } from '@/components/ui/card'
import { isDemo } from '@/mocks/demo-data'
import type { Finding, Project, ScanJob } from '@/types/domain'

interface DashboardKpiRowProps {
  projects: Project[]
  scans: ScanJob[]
  findings: Finding[] | null
}

interface KpiItem {
  label: string
  value: number | string
  subtext: string
  icon: LucideIcon
  accentClass: string
}

export function DashboardKpiRow({ projects, scans, findings }: DashboardKpiRowProps) {
  const activeProjects = projects.filter((p) => p.status === 'active').length
  const pendingScopeProjects = projects.filter((p) => p.status === 'pending_scope').length

  const runningScans = scans.filter((s) => s.status === 'running').length
  const queuedScans = scans.filter((s) => s.status === 'queued').length
  const realCompletedScans = scans.filter(
    (s) => s.status === 'completed' && s.execution_mode === 'real',
  ).length
  const simulations = scans.filter(
    (s) => s.status === 'completed' && s.execution_mode === 'simulation',
  ).length
  const pipelineTests = scans.filter(
    (s) => s.status === 'completed' && s.execution_mode === 'orchestration_test',
  ).length

  const openFindings = (findings ?? []).filter(
    (f) => f.status === 'open' || f.status === 'in_remediation',
  )
  const confirmedOpenCount = openFindings.filter((f) => f.confidence === 'confirmed').length

  const criticalOpen = openFindings.filter((f) => f.severity === 'critical')
  const regressedCriticalCount = criticalOpen.filter((f) => f.regressed).length

  const items: KpiItem[] = [
    {
      label: 'Active Projects',
      value: activeProjects,
      subtext: `${pendingScopeProjects} pending scope approval`,
      icon: FolderKanban,
      accentClass: 'text-[#22d3ee]',
    },
    {
      label: 'Running Scans',
      value: runningScans,
      subtext: `${queuedScans} queued · ${realCompletedScans} real completed · ${pipelineTests} pipeline test${pipelineTests === 1 ? '' : 's'} · ${simulations} simulation${simulations === 1 ? '' : 's'}`,
      icon: Radar,
      accentClass: 'text-[#22d3ee]',
    },
    {
      label: 'Open Findings',
      value: findings ? openFindings.length : '—',
      subtext: findings ? `${confirmedOpenCount} confirmed by scanner` : 'Unavailable',
      icon: ShieldAlert,
      accentClass: 'text-[#fbbf24]',
    },
    {
      label: 'Critical Findings',
      value: findings ? criticalOpen.length : '—',
      subtext: findings ? `${regressedCriticalCount} regressed after fix` : 'Unavailable',
      icon: AlertOctagon,
      accentClass: 'text-[#ef4444]',
    },
  ]

  return (
    <section aria-label="Key security metrics" className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
      {items.map((item) => {
        const Icon = item.icon
        return (
          <Card
            key={item.label}
            className="border-[#1e293b] bg-[#0f172a] transition-colors hover:border-[#22d3ee]/30"
          >
            <CardContent className="p-5">
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2 text-xs font-medium text-[#94a3b8]">
                  <Icon className={`h-4 w-4 shrink-0 ${item.accentClass}`} aria-hidden="true" />
                  <span>{item.label}</span>
                </div>
                {isDemo ? (
                  <Badge className="border border-[#ef4444]/40 bg-[#ef4444]/15 px-1.5 py-0 text-[10px] font-semibold uppercase tracking-wider text-[#ef4444]">
                    DEMO
                  </Badge>
                ) : null}
              </div>
              <p className="mt-3 text-3xl font-bold tracking-tight text-[#f8fafc] tabular-nums">
                {item.value}
              </p>
              <p className="mt-1.5 text-xs text-[#94a3b8] tabular-nums">{item.subtext}</p>
            </CardContent>
          </Card>
        )
      })}
    </section>
  )
}
