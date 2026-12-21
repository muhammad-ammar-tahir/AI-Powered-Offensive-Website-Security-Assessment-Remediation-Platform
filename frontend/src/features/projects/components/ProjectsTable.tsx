import { useMemo, useState } from 'react'
import {
  flexRender,
  getCoreRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
} from '@tanstack/react-table'
import { ArrowUpDown, ChevronLeft, ChevronRight, ExternalLink } from 'lucide-react'
import { Link } from 'react-router-dom'

import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { RunScanButton } from '@/features/projects/components/RunScanButton'
import type { ProjectRow } from '@/features/projects/hooks/useProjectsData'
import { formatRelativeTime } from '@/lib/formatters'
import type { FindingSeverity, ProjectEnvironment } from '@/types/domain'

interface ProjectsTableProps {
  rows: ProjectRow[]
}

const ENV_BADGE: Record<ProjectEnvironment, string> = {
  production: 'border-[#ef4444]/40 bg-[#ef4444]/10 text-[#ef4444]',
  staging: 'border-[#fbbf24]/40 bg-[#fbbf24]/10 text-[#fbbf24]',
  development: 'border-[#22d3ee]/40 bg-[#22d3ee]/10 text-[#22d3ee]',
}

const SEVERITY_PILLS: Array<{ key: FindingSeverity; label: string; classes: string }> = [
  { key: 'critical', label: 'C', classes: 'border-[#ef4444]/40 bg-[#ef4444]/15 text-[#ef4444]' },
  { key: 'high', label: 'H', classes: 'border-[#fbbf24]/40 bg-[#fbbf24]/15 text-[#fbbf24]' },
  { key: 'medium', label: 'M', classes: 'border-[#22d3ee]/40 bg-[#22d3ee]/15 text-[#22d3ee]' },
  { key: 'low', label: 'L', classes: 'border-[#34d399]/40 bg-[#34d399]/15 text-[#34d399]' },
]

function getInitials(name: string): string {
  return name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? '')
    .join('')
}

export function ProjectsTable({ rows }: ProjectsTableProps) {
  const [sorting, setSorting] = useState<SortingState>([])

  const columns = useMemo<ColumnDef<ProjectRow>[]>(
    () => [
      {
        id: 'name',
        accessorFn: (row) => row.project.name,
        header: ({ column }) => (
          <button
            type="button"
            onClick={() => column.toggleSorting(column.getIsSorted() === 'asc')}
            className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8] hover:text-[#f8fafc]"
          >
            Project
            <ArrowUpDown className="h-3 w-3" aria-hidden="true" />
          </button>
        ),
        cell: ({ row }) => {
          const { project } = row.original
          return (
            <div className="flex items-center gap-2">
              <span className="font-medium text-[#f8fafc]">{project.name}</span>
              <Badge
                variant="outline"
                className={`rounded-full text-[10px] font-medium capitalize ${ENV_BADGE[project.environment]}`}
              >
                {project.environment}
              </Badge>
            </div>
          )
        },
      },
      {
        id: 'url',
        accessorFn: (row) => row.project.url,
        header: 'Target URL',
        cell: ({ row }) => (
          <span className="font-mono text-xs text-[#94a3b8]">{row.original.project.url}</span>
        ),
      },
      {
        id: 'owner',
        accessorFn: (row) => row.project.owner,
        header: 'Owner',
        cell: ({ row }) => (
          <div className="flex items-center gap-2">
            <Avatar className="h-6 w-6 border border-[#1e293b]">
              <AvatarFallback className="bg-[#162033] text-[10px] font-medium text-[#22d3ee]">
                {getInitials(row.original.project.owner)}
              </AvatarFallback>
            </Avatar>
            <span className="text-xs text-[#f8fafc]">{row.original.project.owner}</span>
          </div>
        ),
      },
      {
        id: 'scopeSummary',
        accessorFn: (row) => row.project.scopeSummary,
        header: 'Scope Summary',
        cell: ({ row }) => (
          <span className="font-mono text-xs text-[#94a3b8]">
            {row.original.project.scopeSummary}
          </span>
        ),
      },
      {
        id: 'lastScanAt',
        accessorFn: (row) => row.project.lastScanAt ?? '',
        header: ({ column }) => (
          <button
            type="button"
            onClick={() => column.toggleSorting(column.getIsSorted() === 'asc')}
            className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8] hover:text-[#f8fafc]"
          >
            Last Scan
            <ArrowUpDown className="h-3 w-3" aria-hidden="true" />
          </button>
        ),
        cell: ({ row }) => {
          const { project, lastScanDepth } = row.original
          return (
            <div className="flex items-center gap-2">
              <span className="text-xs text-[#94a3b8] tabular-nums">
                {formatRelativeTime(project.lastScanAt)}
              </span>
              {lastScanDepth ? (
                <Badge
                  variant="outline"
                  className="border-[#334155] bg-[#090d16] text-[10px] capitalize text-[#94a3b8]"
                >
                  {lastScanDepth}
                </Badge>
              ) : null}
            </div>
          )
        },
      },
      {
        id: 'severities',
        header: 'Severities',
        cell: ({ row }) => {
          const counts = row.original.severityCounts
          if (!counts) return <span>Unavailable</span>
          const hasAny = SEVERITY_PILLS.some((p) => counts[p.key] > 0)
          if (!hasAny) {
            return <span className="text-xs text-[#94a3b8]">—</span>
          }
          return (
            <div className="flex flex-wrap items-center gap-1">
              {SEVERITY_PILLS.map((pill) =>
                counts[pill.key] > 0 ? (
                  <span
                    key={pill.key}
                    className={`inline-flex items-center rounded-full border px-1.5 py-0.5 font-mono text-[10px] font-semibold tabular-nums ${pill.classes}`}
                  >
                    {pill.label}:{counts[pill.key]}
                  </span>
                ) : null,
              )}
            </div>
          )
        },
      },
      {
        id: 'actions',
        header: () => <div className="text-right">Actions</div>,
        cell: ({ row }) => {
          const { project, scopeApproved } = row.original
          return (
            <div className="flex justify-end gap-2">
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

              <RunScanButton
                project={project}
                scopeApproved={scopeApproved}
                assessmentConfig={row.original.assessmentConfig}
              />
            </div>
          )
        },
      },
    ],
    [],
  )

  const table = useReactTable({
    data: rows,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    initialState: {
      pagination: { pageSize: 10 },
    },
  })

  return (
    <div className="overflow-hidden rounded-xl border border-[#1e293b] bg-[#0f172a]">
      <Table>
        <TableHeader>
          {table.getHeaderGroups().map((headerGroup) => (
            <TableRow key={headerGroup.id} className="border-[#1e293b] hover:bg-transparent">
              {headerGroup.headers.map((header) => (
                <TableHead
                  key={header.id}
                  className="px-4 text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]"
                >
                  {header.isPlaceholder
                    ? null
                    : flexRender(header.column.columnDef.header, header.getContext())}
                </TableHead>
              ))}
            </TableRow>
          ))}
        </TableHeader>
        <TableBody>
          {table.getRowModel().rows.map((row) => (
            <TableRow key={row.id} className="border-[#1e293b] hover:bg-[#162033]/40">
              {row.getVisibleCells().map((cell) => (
                <TableCell key={cell.id} className="px-4 py-3.5">
                  {flexRender(cell.column.columnDef.cell, cell.getContext())}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>

      <div className="flex items-center justify-between border-t border-[#1e293b] px-4 py-3 text-xs text-[#94a3b8]">
        <span className="tabular-nums">
          Page {table.getState().pagination.pageIndex + 1} of {Math.max(table.getPageCount(), 1)} (
          {rows.length} projects)
        </span>
        <div className="flex items-center gap-2">
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => table.previousPage()}
            disabled={!table.getCanPreviousPage()}
            className="h-8 border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033] disabled:opacity-40"
          >
            <ChevronLeft className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
            Previous
          </Button>
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => table.nextPage()}
            disabled={!table.getCanNextPage()}
            className="h-8 border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033] disabled:opacity-40"
          >
            Next
            <ChevronRight className="ml-1 h-3.5 w-3.5" aria-hidden="true" />
          </Button>
        </div>
      </div>
    </div>
  )
}
