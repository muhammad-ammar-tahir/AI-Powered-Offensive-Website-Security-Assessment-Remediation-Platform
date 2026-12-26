import { ChevronRight, Radar } from 'lucide-react'
import { Link } from 'react-router-dom'

import { ExecutionModeBadge } from '@/components/shared/ExecutionModeBadge'
import { StatusPill } from '@/components/shared/StatusPill'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { formatRelativeTime } from '@/lib/formatters'
import type { Project, ScanJob } from '@/types/domain'

interface RecentScanActivityCardProps {
  scans: ScanJob[]
  projects: Project[]
}

export function RecentScanActivityCard({ scans, projects }: RecentScanActivityCardProps) {
  const projectMap = new Map(projects.map((p) => [p.id, p]))
  const sortedScans = [...scans].sort(
    (a, b) => new Date(b.startedAt).getTime() - new Date(a.startedAt).getTime(),
  )

  return (
    <Card className="h-full gap-0 py-0">
      <CardHeader className="flex flex-row items-center justify-between border-b border-[#1e293b] px-5 py-4">
        <CardTitle className="text-base font-semibold text-[#f8fafc]">
          Recent Scan Activity
        </CardTitle>
        <Link
          to="/scans"
          className="text-xs font-medium text-[#22d3ee] transition-colors hover:text-[#22d3ee]/80"
        >
          View all
        </Link>
      </CardHeader>
      <CardContent className="grid flex-1 content-center p-0">
        {sortedScans.length === 0 ? (
          <div className="flex flex-col items-center justify-center px-5 py-10 text-center">
            <Radar className="h-5 w-5 text-[#94a3b8]" aria-hidden="true" />
            <p className="mt-2 text-sm text-[#94a3b8]">No scans recorded yet.</p>
          </div>
        ) : (
          <ul className="divide-y divide-[#1e293b]">
            {sortedScans.map((scan) => {
              const project = projectMap.get(scan.projectId)
              return (
                <li key={scan.id}>
                  <Link
                    to={`/scans/${scan.id}`}
                    className="flex items-center justify-between gap-3 px-5 py-3.5 transition-colors hover:bg-[#162033]/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#22d3ee]"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="truncate text-sm font-medium text-[#f8fafc]">
                          {project?.name ?? scan.projectId}
                        </span>
                        <Badge
                          variant="outline"
                          className="border-[#334155] bg-[#090d16] text-[11px] font-medium capitalize text-[#94a3b8]"
                        >
                          {scan.depth}
                        </Badge>
                        <ExecutionModeBadge mode={scan.execution_mode} />
                      </div>
                      <p className="mt-0.5 truncate text-xs text-[#94a3b8]">
                        <span className="font-mono">{scan.id}</span> · {scan.stage}
                      </p>
                      {scan.status === 'running' && Number.isFinite(scan.progress) && (
                        <div className="mt-2 flex items-center gap-2">
                          <progress
                            aria-label="Scan progress"
                            value={scan.progress}
                            max={100}
                            className="h-1.5 w-full min-w-0 accent-primary"
                          />
                          <span className="font-mono text-xs text-primary">{scan.progress}%</span>
                        </div>
                      )}
                    </div>

                    <div className="flex shrink-0 items-center gap-3">
                      <StatusPill status={scan.status} />
                      <span className="hidden text-xs text-[#94a3b8] tabular-nums sm:inline">
                        {formatRelativeTime(scan.startedAt)}
                      </span>
                      <ChevronRight className="h-4 w-4 text-[#94a3b8]" aria-hidden="true" />
                    </div>
                  </Link>
                </li>
              )
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}
