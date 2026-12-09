import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Download,
  History,
  Lock,
  RotateCcw,
} from 'lucide-react'
import { toast } from 'sonner'

import { EmptyState } from '@/components/shared/EmptyState'
import { LoadingSkeleton } from '@/components/shared/LoadingSkeleton'
import { PageHeader } from '@/components/shared/PageHeader'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useDebounce } from '@/hooks/useDebounce'
import { formatDate } from '@/lib/formatters'
import { queryKeys } from '@/lib/query-keys'
import { isDemo } from '@/mocks/demo-data'
import { auditService } from '@/services/audit.service'
import type { AuditLog } from '@/types/domain'

const PAGE_SIZE = 10

function getInitials(name: string): string {
  return name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? '')
    .join('')
}

function buildRedactedPayload(log: AuditLog) {
  return {
    id: log.id,
    timestamp: log.timestamp,
    actor: {
      id: log.actor.id,
      name: log.actor.name,
      role: log.actor.role,
    },
    action: log.action,
    target: log.target,
    ip: log.ip,
    result: log.result,
    credentials: '[REDACTED]',
    sessionToken: '[REDACTED]',
  }
}

export function AuditLogsPage() {
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [actorQuery, setActorQuery] = useState('')
  const [actionFilter, setActionFilter] = useState('all')
  const [projectQuery, setProjectQuery] = useState('')
  const [page, setPage] = useState(1)
  const [selectedLog, setSelectedLog] = useState<AuditLog | null>(null)

  const debouncedActor = useDebounce(actorQuery, 200)
  const debouncedProject = useDebounce(projectQuery, 200)

  const logsQuery = useQuery({
    queryKey: queryKeys.audit.list(),
    queryFn: () => auditService.list(),
  })

  const logs = useMemo(() => logsQuery.data ?? [], [logsQuery.data])

  const actionTypes = useMemo(() => Array.from(new Set(logs.map((l) => l.action))).sort(), [logs])

  const filteredLogs = useMemo(() => {
    const actorLower = debouncedActor.trim().toLowerCase()
    const projLower = debouncedProject.trim().toLowerCase()

    return logs.filter((log) => {
      if (actorLower && !log.actor.name.toLowerCase().includes(actorLower)) return false
      if (projLower && !log.target.toLowerCase().includes(projLower)) return false
      if (actionFilter !== 'all' && log.action !== actionFilter) return false
      if (dateFrom && log.timestamp.slice(0, 10) < dateFrom) return false
      if (dateTo && log.timestamp.slice(0, 10) > dateTo) return false
      return true
    })
  }, [logs, debouncedActor, debouncedProject, actionFilter, dateFrom, dateTo])

  const pageCount = Math.max(1, Math.ceil(filteredLogs.length / PAGE_SIZE))
  const safePage = Math.min(page, pageCount)
  const pagedLogs = filteredLogs.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE)

  const handleExportCsv = () => {
    const header = ['Timestamp', 'Actor', 'Role', 'Action', 'Target', 'IP', 'Result']
    const rows = filteredLogs.map((l) => [
      l.timestamp,
      l.actor.name,
      l.actor.role,
      l.action,
      l.target,
      l.ip,
      l.result,
    ])
    const csv = [header, ...rows]
      .map((cols) => cols.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(','))
      .join('\n')

    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `audit-logs-${new Date().toISOString().slice(0, 10)}.csv`
    link.click()
    URL.revokeObjectURL(url)
    toast.success('Exported audit logs CSV')
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Audit Logs"
        subtitle="Immutable record of all platform actions"
        actions={
          <div className="flex items-center gap-2.5">
            {isDemo ? (
              <Badge className="border border-[#ef4444]/40 bg-[#ef4444]/15 px-2.5 py-1 text-xs font-semibold uppercase tracking-wider text-[#ef4444]">
                DEMO
              </Badge>
            ) : null}
            <Button
              type="button"
              variant="ghost"
              disabled={filteredLogs.length === 0}
              onClick={handleExportCsv}
              className="border border-[#1e293b] bg-[#0f172a] text-xs text-[#f8fafc] hover:bg-[#162033]"
            >
              <Download className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
              Export CSV
            </Button>
          </div>
        }
      />

      <div
        role="status"
        className="flex items-center gap-2 rounded-xl border border-[#1e293b] bg-[#0f172a] px-4 py-2.5 text-xs text-[#94a3b8]"
      >
        <Lock className="h-3.5 w-3.5 shrink-0 text-[#22d3ee]" aria-hidden="true" />
        <span>Audit logs are append-only and retained per policy.</span>
      </div>

      <div className="grid gap-3 rounded-xl border border-[#1e293b] bg-[#0f172a] p-4 sm:grid-cols-2 lg:grid-cols-5">
        <Input
          type="date"
          value={dateFrom}
          onChange={(e) => {
            setDateFrom(e.target.value)
            setPage(1)
          }}
          aria-label="Date from"
          className="border-[#1e293b] bg-[#090d16] font-mono text-xs text-[#f8fafc]"
        />
        <Input
          type="date"
          value={dateTo}
          onChange={(e) => {
            setDateTo(e.target.value)
            setPage(1)
          }}
          aria-label="Date to"
          className="border-[#1e293b] bg-[#090d16] font-mono text-xs text-[#f8fafc]"
        />
        <Input
          value={actorQuery}
          onChange={(e) => {
            setActorQuery(e.target.value)
            setPage(1)
          }}
          placeholder="Filter actor..."
          aria-label="Filter by actor"
          className="border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc]"
        />
        <Select
          value={actionFilter}
          onValueChange={(val) => {
            setActionFilter(val)
            setPage(1)
          }}
        >
          <SelectTrigger
            aria-label="Filter by action type"
            className="border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc]"
          >
            <SelectValue placeholder="Action type" />
          </SelectTrigger>
          <SelectContent className="border-[#1e293b] bg-[#0f172a] text-[#f8fafc]">
            <SelectItem value="all">All Actions</SelectItem>
            {actionTypes.map((action) => (
              <SelectItem key={action} value={action}>
                {action}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Input
          value={projectQuery}
          onChange={(e) => {
            setProjectQuery(e.target.value)
            setPage(1)
          }}
          placeholder="Filter project or target..."
          aria-label="Filter by project"
          className="border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc]"
        />
      </div>

      {logsQuery.isLoading ? (
        <LoadingSkeleton variant="table-row" count={5} columns={6} />
      ) : logsQuery.error ? (
        <div
          role="alert"
          className="flex flex-col items-center justify-center rounded-xl border border-[#ef4444]/40 bg-[#0f172a] px-6 py-10 text-center"
        >
          <AlertTriangle className="h-6 w-6 text-[#ef4444]" aria-hidden="true" />
          <h2 className="mt-3 text-base font-semibold text-[#f8fafc]">Failed to load audit logs</h2>
          <p className="mt-1 font-mono text-xs text-[#94a3b8]">AUDIT_LOGS_FETCH_FAILED</p>
          <Button
            type="button"
            onClick={() => void logsQuery.refetch()}
            className="mt-4 bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
          >
            <RotateCcw className="mr-1.5 h-4 w-4" aria-hidden="true" />
            Retry
          </Button>
        </div>
      ) : pagedLogs.length === 0 ? (
        <EmptyState
          icon={History}
          title="No audit events match current filters"
          description="Adjust date range, actor, action, or target filters."
          action={
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                setDateFrom('')
                setDateTo('')
                setActorQuery('')
                setActionFilter('all')
                setProjectQuery('')
                setPage(1)
              }}
              className="border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033]"
            >
              Reset filters
            </Button>
          }
        />
      ) : (
        <div className="overflow-hidden rounded-xl border border-[#1e293b] bg-[#0f172a]">
          <Table>
            <TableHeader>
              <TableRow className="border-[#1e293b] hover:bg-transparent">
                <TableHead className="px-4 text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                  Timestamp
                </TableHead>
                <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                  Actor
                </TableHead>
                <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                  Action
                </TableHead>
                <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                  Target
                </TableHead>
                <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                  IP
                </TableHead>
                <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                  Result
                </TableHead>
                <TableHead className="w-10 px-4" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {pagedLogs.map((log) => (
                <TableRow
                  key={log.id}
                  onClick={() => setSelectedLog(log)}
                  className="group cursor-pointer border-[#1e293b] hover:bg-[#162033]/50"
                >
                  <TableCell className="px-4 py-3 font-mono text-xs text-[#94a3b8] tabular-nums">
                    {formatDate(log.timestamp)}
                  </TableCell>
                  <TableCell>
                    <div className="flex items-center gap-2">
                      <Avatar className="h-6 w-6 border border-[#1e293b]">
                        <AvatarFallback className="bg-[#162033] text-[10px] font-medium text-[#22d3ee]">
                          {getInitials(log.actor.name)}
                        </AvatarFallback>
                      </Avatar>
                      <span className="text-xs font-medium text-[#f8fafc]">{log.actor.name}</span>
                      <Badge
                        variant="outline"
                        className="border-[#334155] bg-[#090d16] text-[10px] uppercase text-[#94a3b8]"
                      >
                        {log.actor.role}
                      </Badge>
                    </div>
                  </TableCell>
                  <TableCell className="font-mono text-xs text-[#22d3ee]">{log.action}</TableCell>
                  <TableCell className="font-mono text-xs text-[#f8fafc]">{log.target}</TableCell>
                  <TableCell className="font-mono text-xs text-[#94a3b8] tabular-nums">
                    {log.ip}
                  </TableCell>
                  <TableCell>
                    <Badge
                      variant="outline"
                      className={
                        log.result === 'success'
                          ? 'border-[#34d399]/40 bg-[#34d399]/15 text-[11px] capitalize text-[#34d399]'
                          : 'border-[#ef4444]/40 bg-[#ef4444]/15 text-[11px] capitalize text-[#ef4444]'
                      }
                    >
                      {log.result}
                    </Badge>
                  </TableCell>
                  <TableCell className="px-4 text-right">
                    <ChevronRight
                      className="h-4 w-4 text-[#94a3b8] opacity-0 transition-opacity group-hover:opacity-100"
                      aria-hidden="true"
                    />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>

          <div className="flex items-center justify-between border-t border-[#1e293b] px-4 py-3 text-xs text-[#94a3b8]">
            <span className="tabular-nums">
              Page {safePage} of {pageCount} ({filteredLogs.length} events)
            </span>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={safePage <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="h-8 border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033] disabled:opacity-40"
              >
                <ChevronLeft className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                Previous
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={safePage >= pageCount}
                onClick={() => setPage((p) => Math.min(pageCount, p + 1))}
                className="h-8 border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033] disabled:opacity-40"
              >
                Next
                <ChevronRight className="ml-1 h-3.5 w-3.5" aria-hidden="true" />
              </Button>
            </div>
          </div>
        </div>
      )}

      <Dialog open={Boolean(selectedLog)} onOpenChange={(open) => !open && setSelectedLog(null)}>
        <DialogContent className="max-w-xl border-[#1e293b] bg-[#0f172a] text-[#f8fafc]">
          <DialogHeader>
            <DialogTitle>Audit Event Payload</DialogTitle>
            <DialogDescription className="font-mono text-xs text-[#94a3b8]">
              {selectedLog?.id} · {selectedLog?.action}
            </DialogDescription>
          </DialogHeader>
          {selectedLog ? (
            <pre className="max-h-96 overflow-auto rounded-lg border border-[#1e293b] bg-[#090d16] p-4 font-mono text-xs text-[#f8fafc]">
              {JSON.stringify(buildRedactedPayload(selectedLog), null, 2)}
            </pre>
          ) : null}
        </DialogContent>
      </Dialog>
    </div>
  )
}
