import { useMemo, useState } from 'react'
import {
  flexRender,
  getCoreRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
  type VisibilityState,
} from '@tanstack/react-table'
import { ArrowUpDown, ChevronLeft, ChevronRight, Columns3, Eye, UserPlus } from 'lucide-react'
import { Link } from 'react-router-dom'

import { ConfidenceBadge, type ConfidenceLevel } from '@/components/shared/ConfidenceBadge'
import { SeverityBadge } from '@/components/shared/SeverityBadge'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { compareSeverity, formatRelativeTime } from '@/lib/formatters'
import { cn } from '@/lib/utils'
import type { Finding, FindingConfidence, FindingSeverity, FindingStatus } from '@/types/domain'

const CONFIDENCE_MAP: Record<FindingConfidence, ConfidenceLevel> = {
  confirmed: 'Confirmed',
  potential: 'Potential',
  informational: 'Informational',
}

const SEVERITY_BORDER: Record<FindingSeverity, string> = {
  critical: 'border-l-2 border-l-[#ef4444]',
  high: 'border-l-2 border-l-[#fbbf24]',
  medium: 'border-l-2 border-l-[#22d3ee]',
  low: 'border-l-2 border-l-[#34d399]',
  info: 'border-l-2 border-l-[#94a3b8]',
}

const STATUS_BADGE: Record<FindingStatus, { label: string; classes: string }> = {
  open: {
    label: 'Open',
    classes: 'border-[#ef4444]/40 bg-[#ef4444]/15 text-[#ef4444]',
  },
  in_remediation: {
    label: 'In Remediation',
    classes: 'border-[#fbbf24]/40 bg-[#fbbf24]/15 text-[#fbbf24]',
  },
  fixed: {
    label: 'Fixed',
    classes: 'border-[#34d399]/40 bg-[#34d399]/15 text-[#34d399]',
  },
  accepted_risk: {
    label: 'Accepted Risk',
    classes: 'border-[#334155] bg-[#162033] text-[#94a3b8]',
  },
}

interface FindingsTableProps {
  findings: Finding[]
  projectNames: Map<string, string>
  onAssign: (finding: Finding) => void
}

export function FindingsTable({ findings, projectNames, onAssign }: FindingsTableProps) {
  const [sorting, setSorting] = useState<SortingState>([])
  const [columnVisibility, setColumnVisibility] = useState<VisibilityState>({})

  const columns = useMemo<ColumnDef<Finding>[]>(
    () => [
      {
        id: 'severity',
        accessorFn: (row) => row.severity,
        sortingFn: (a, b) => compareSeverity(a.original.severity, b.original.severity),
        header: ({ column }) => (
          <button
            type="button"
            onClick={() => column.toggleSorting(column.getIsSorted() === 'asc')}
            className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8] hover:text-[#f8fafc]"
          >
            Severity
            <ArrowUpDown className="h-3 w-3" aria-hidden="true" />
          </button>
        ),
        cell: ({ row }) => <SeverityBadge severity={row.original.severity} />,
      },
      {
        id: 'title',
        accessorFn: (row) => row.title,
        header: ({ column }) => (
          <button
            type="button"
            onClick={() => column.toggleSorting(column.getIsSorted() === 'asc')}
            className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8] hover:text-[#f8fafc]"
          >
            Finding
            <ArrowUpDown className="h-3 w-3" aria-hidden="true" />
          </button>
        ),
        cell: ({ row }) => {
          const finding = row.original
          return (
            <div className="min-w-0 space-y-0.5">
              <div className="flex flex-wrap items-center gap-2">
                <Link
                  to={`/findings/${finding.id}`}
                  className="font-medium text-[#f8fafc] hover:text-[#22d3ee]"
                >
                  {finding.title}
                </Link>
                {finding.regressed ? (
                  <Badge className="border border-[#ef4444]/50 bg-[#ef4444]/20 px-1.5 py-0 text-[10px] font-semibold uppercase tracking-wider text-[#ef4444]">
                    REGRESSED
                  </Badge>
                ) : null}
              </div>
              <p className="font-mono text-xs text-[#94a3b8]">{finding.component}</p>
            </div>
          )
        },
      },
      {
        id: 'project',
        accessorFn: (row) => projectNames.get(row.projectId) ?? row.projectId,
        header: 'Project',
        cell: ({ row }) => (
          <span className="text-xs text-[#f8fafc]">
            {projectNames.get(row.original.projectId) ?? row.original.projectId}
          </span>
        ),
      },
      {
        id: 'confidence',
        accessorFn: (row) => row.confidence,
        header: 'Confidence',
        cell: ({ row }) => <ConfidenceBadge confidence={CONFIDENCE_MAP[row.original.confidence]} />,
      },
      {
        id: 'status',
        accessorFn: (row) => row.status,
        header: 'Status',
        cell: ({ row }) => {
          const meta = STATUS_BADGE[row.original.status]
          return (
            <Badge
              variant="outline"
              className={`rounded-full text-[11px] font-medium ${meta.classes}`}
            >
              {meta.label}
            </Badge>
          )
        },
      },
      {
        id: 'seen',
        accessorFn: (row) => row.lastSeen,
        header: ({ column }) => (
          <button
            type="button"
            onClick={() => column.toggleSorting(column.getIsSorted() === 'asc')}
            className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8] hover:text-[#f8fafc]"
          >
            First / Last Seen
            <ArrowUpDown className="h-3 w-3" aria-hidden="true" />
          </button>
        ),
        cell: ({ row }) => (
          <div className="space-y-0.5 text-xs tabular-nums">
            <p className="text-[#94a3b8]">{formatRelativeTime(row.original.firstSeen)}</p>
            <p className="text-[#f8fafc]">{formatRelativeTime(row.original.lastSeen)}</p>
          </div>
        ),
      },
      {
        id: 'actions',
        header: () => <div className="text-right">Actions</div>,
        enableHiding: false,
        cell: ({ row }) => (
          <div className="flex justify-end gap-2">
            <Button
              asChild
              size="sm"
              variant="outline"
              className="h-8 border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033]"
            >
              <Link to={`/findings/${row.original.id}`}>
                <Eye className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                View
              </Link>
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => onAssign(row.original)}
              className="h-8 border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033]"
            >
              <UserPlus className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
              Assign
            </Button>
          </div>
        ),
      },
    ],
    [onAssign, projectNames],
  )

  const table = useReactTable({
    data: findings,
    columns,
    state: { sorting, columnVisibility },
    onSortingChange: setSorting,
    onColumnVisibilityChange: setColumnVisibility,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    initialState: {
      pagination: { pageSize: 10 },
    },
  })

  return (
    <div className="overflow-hidden rounded-xl border border-[#1e293b] bg-[#0f172a]">
      <div className="flex items-center justify-end border-b border-[#1e293b] px-4 py-2.5">
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="h-8 border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033]"
            >
              <Columns3 className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
              Columns
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent
            align="end"
            className="w-44 border-[#1e293b] bg-[#0f172a] text-[#f8fafc]"
          >
            <DropdownMenuLabel className="text-xs text-[#94a3b8]">Toggle columns</DropdownMenuLabel>
            <DropdownMenuSeparator className="bg-[#1e293b]" />
            {table
              .getAllColumns()
              .filter((col) => col.getCanHide())
              .map((col) => (
                <DropdownMenuCheckboxItem
                  key={col.id}
                  checked={col.getIsVisible()}
                  onCheckedChange={(val) => col.toggleVisibility(Boolean(val))}
                  className="capitalize text-xs"
                >
                  {col.id}
                </DropdownMenuCheckboxItem>
              ))}
          </DropdownMenuContent>
        </DropdownMenu>
      </div>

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
          {table.getRowModel().rows.map((row) => {
            const isRegressed = row.original.regressed === true
            return (
              <TableRow
                key={row.id}
                className={cn(
                  'border-[#1e293b]',
                  SEVERITY_BORDER[row.original.severity],
                  isRegressed ? 'bg-[#ef4444]/8 hover:bg-[#ef4444]/12' : 'hover:bg-[#162033]/40',
                )}
              >
                {row.getVisibleCells().map((cell) => (
                  <TableCell key={cell.id} className="px-4 py-3.5">
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </TableCell>
                ))}
              </TableRow>
            )
          })}
        </TableBody>
      </Table>

      <div className="flex items-center justify-between border-t border-[#1e293b] px-4 py-3 text-xs text-[#94a3b8]">
        <span className="tabular-nums">
          Page {table.getState().pagination.pageIndex + 1} of {Math.max(table.getPageCount(), 1)} (
          {findings.length} findings)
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
