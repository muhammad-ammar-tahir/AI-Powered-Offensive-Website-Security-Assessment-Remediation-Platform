import { ExternalLink, Play } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { useAuth } from '@/features/auth'
import { formatRelativeTime } from '@/lib/formatters'
import type { AuthorizedScope, Finding, Project } from '@/types/domain'

interface AuthorizedProjectsTableProps {
  projects: Project[]
  findings: Finding[] | null
  scopeByProjectId: Map<string, AuthorizedScope>
}

const PROJECT_STATUS_STYLES: Record<Project['status'], { label: string; classes: string }> = {
  active: {
    label: 'Approved',
    classes: 'border-[#34d399]/40 bg-[#34d399]/15 text-[#34d399]',
  },
  paused: {
    label: 'Paused',
    classes: 'border-[#fbbf24]/40 bg-[#fbbf24]/15 text-[#fbbf24]',
  },
  pending_scope: {
    label: 'Pending Scope',
    classes: 'border-[#fbbf24]/40 bg-[#fbbf24]/15 text-[#fbbf24]',
  },
  archived: {
    label: 'Archived',
    classes: 'border-[#334155] bg-[#162033] text-[#94a3b8]',
  },
}

export function AuthorizedProjectsTable({
  projects,
  findings,
  scopeByProjectId,
}: AuthorizedProjectsTableProps) {
  const navigate = useNavigate()
  const { currentUser } = useAuth()
  const isHead = currentUser?.role === 'head'

  const openFindingsCountByProject = new Map<string, number>()
  for (const f of findings ?? []) {
    if (f.status === 'open' || f.status === 'in_remediation') {
      openFindingsCountByProject.set(
        f.projectId,
        (openFindingsCountByProject.get(f.projectId) ?? 0) + 1,
      )
    }
  }

  return (
    <Card className="border-[#1e293b] bg-[#0f172a]">
      <CardHeader className="flex flex-row items-center justify-between border-b border-[#1e293b] px-5 py-4">
        <CardTitle className="text-base font-semibold text-[#f8fafc]">
          Authorized Projects
        </CardTitle>
        <Link
          to="/projects"
          className="text-xs font-medium text-[#22d3ee] transition-colors hover:text-[#22d3ee]/80"
        >
          Manage projects
        </Link>
      </CardHeader>
      <CardContent className="p-0">
        <Table>
          <TableHeader>
            <TableRow className="border-[#1e293b] hover:bg-transparent">
              <TableHead className="px-5 text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                Project
              </TableHead>
              <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                Target URL
              </TableHead>
              <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                Last Scan
              </TableHead>
              <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                Open Findings
              </TableHead>
              <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                Status
              </TableHead>
              <TableHead className="px-5 text-right text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                Actions
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {projects.map((project) => {
              const scope = scopeByProjectId.get(project.id)
              const scopeApproved = scope?.approved === true
              const openCount = findings
                ? (openFindingsCountByProject.get(project.id) ?? 0)
                : 'Unavailable'
              const statusMeta = PROJECT_STATUS_STYLES[project.status]

              return (
                <TableRow key={project.id} className="border-[#1e293b] hover:bg-[#162033]/40">
                  <TableCell className="px-5 py-3.5">
                    <div className="font-medium text-[#f8fafc]">{project.name}</div>
                    <div className="text-xs text-[#94a3b8]">{project.owner}</div>
                  </TableCell>
                  <TableCell className="font-mono text-xs text-[#94a3b8]">{project.url}</TableCell>
                  <TableCell className="text-xs text-[#94a3b8] tabular-nums">
                    {formatRelativeTime(project.lastScanAt)}
                  </TableCell>
                  <TableCell className="font-mono text-xs font-medium text-[#f8fafc] tabular-nums">
                    {openCount}
                  </TableCell>
                  <TableCell>
                    <Badge
                      variant="outline"
                      className={`rounded-full text-[11px] font-medium ${statusMeta.classes}`}
                    >
                      {statusMeta.label}
                    </Badge>
                  </TableCell>
                  <TableCell className="px-5 text-right">
                    <div className="inline-flex items-center gap-2">
                      <Button
                        asChild
                        size="sm"
                        variant="outline"
                        className="h-8 border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033]"
                      >
                        <Link to={`/projects/${project.id}`}>
                          <ExternalLink className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                          View
                        </Link>
                      </Button>

                      {isHead && scopeApproved ? (
                        <Button
                          type="button"
                          size="sm"
                          onClick={() => navigate(`/scans`)}
                          className="h-8 bg-[#22d3ee] text-xs font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
                        >
                          <Play className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                          Scan
                        </Button>
                      ) : (
                        <Tooltip>
                          <TooltipTrigger asChild>
                            <span className="inline-block">
                              <Button
                                type="button"
                                size="sm"
                                disabled
                                className="h-8 bg-[#22d3ee] text-xs font-semibold text-[#090d16] disabled:opacity-40"
                              >
                                <Play className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                                Scan
                              </Button>
                            </span>
                          </TooltipTrigger>
                          <TooltipContent>
                            {!isHead
                              ? 'Head of Security role required to start scans'
                              : 'Scope must be approved before launching a scan'}
                          </TooltipContent>
                        </Tooltip>
                      )}
                    </div>
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  )
}
