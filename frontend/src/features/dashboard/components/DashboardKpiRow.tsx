import { AlertOctagon, FolderKanban, Radar, ShieldAlert, type LucideIcon } from 'lucide-react'

import { Card, CardContent } from '@/components/ui/card'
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
      accentClass: 'text-primary',
    },
    {
      label: 'Running Scans',
      value: runningScans,
      subtext: `${queuedScans} queued · ${realCompletedScans} real completed · ${pipelineTests} pipeline test${pipelineTests === 1 ? '' : 's'} · ${simulations} simulation${simulations === 1 ? '' : 's'}`,
      icon: Radar,
      accentClass: 'text-violet-400',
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
    <section aria-label="Key security metrics" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {items.map((item) => {
        const Icon = item.icon
        return (
          <Card key={item.label} className="gap-0 bg-card py-0">
            <CardContent className="p-5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-medium text-slate-300">{item.label}</span>
                <span
                  className={`grid size-9 place-items-center rounded-lg bg-current/10 ${item.accentClass}`}
                >
                  <Icon className="size-[18px]" aria-hidden="true" />
                </span>
              </div>
              <p className="mt-1 font-mono text-3xl font-semibold tracking-tight text-[#f8fafc] tabular-nums">
                {item.value}
              </p>
              <p className="mt-2 text-xs leading-5 text-[#94a3b8] tabular-nums">{item.subtext}</p>
            </CardContent>
          </Card>
        )
      })}
    </section>
  )
}
