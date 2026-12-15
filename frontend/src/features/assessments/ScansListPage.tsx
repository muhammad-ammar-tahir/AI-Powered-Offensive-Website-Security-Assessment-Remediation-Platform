import { useQuery } from '@tanstack/react-query'
import { Radar } from 'lucide-react'
import { Link } from 'react-router-dom'

import { CopyableId } from '@/components/shared/CopyableId'
import { EmptyState } from '@/components/shared/EmptyState'
import { ErrorPanel } from '@/components/shared/ErrorPanel'
import { ExecutionModeBadge } from '@/components/shared/ExecutionModeBadge'
import { LoadingSkeleton } from '@/components/shared/LoadingSkeleton'
import { PageHeader } from '@/components/shared/PageHeader'
import { StatusPill } from '@/components/shared/StatusPill'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { NotFoundError } from '@/lib/errors'
import { formatRelativeTime } from '@/lib/formatters'
import { queryKeys } from '@/lib/query-keys'
import { scansService } from '@/services/scans.service'

export function ScansListPage() {
  const scansQuery = useQuery({
    queryKey: queryKeys.scans.list(),
    queryFn: async () => {
      try {
        return await scansService.list()
      } catch (err) {
        if (err instanceof NotFoundError) return []
        throw err
      }
    },
  })

  const scans = scansQuery.data ?? []

  return (
    <div className="space-y-6">
      <PageHeader
        title="Scans"
        subtitle="Controlled assessment executions and live worker telemetry."
        actions={
          <Button asChild className="bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90">
            <Link to="/projects">View Projects</Link>
          </Button>
        }
      />

      {scansQuery.isLoading ? (
        <LoadingSkeleton variant="table-row" count={4} columns={5} />
      ) : scansQuery.error ? (
        <ErrorPanel
          title="Unable to load scans"
          code="SCANS_LIST_FAILED"
          error={scansQuery.error}
          onRetry={() => void scansQuery.refetch()}
        />
      ) : scans.length === 0 ? (
        <EmptyState
          icon={Radar}
          title="No scans launched yet"
          description="Select an approved project to launch a controlled security assessment."
          action={
            <Button asChild className="bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90">
              <Link to="/projects">Browse Projects</Link>
            </Button>
          }
        />
      ) : (
        <Card className="border-[#1e293b] bg-[#0f172a]">
          <CardContent className="divide-y divide-[#1e293b] p-0">
            {scans.map((scan) => (
              <div
                key={scan.id}
                className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5"
              >
                <div className="space-y-1">
                  <div className="flex items-center gap-2.5">
                    <CopyableId value={scan.id} />
                    <Badge
                      variant="outline"
                      className="border-[#1e293b] bg-[#090d16] text-[10px] uppercase text-[#94a3b8]"
                    >
                      {scan.depth}
                    </Badge>
                    <StatusPill status={scan.status} />
                    <ExecutionModeBadge mode={scan.execution_mode} />
                  </div>
                  <p className="text-xs text-[#94a3b8]">
                    Stage: {scan.stage} · Started {formatRelativeTime(scan.startedAt)}
                  </p>
                </div>
                <Button
                  asChild
                  size="sm"
                  variant="outline"
                  className="border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033]"
                >
                  <Link to={`/scans/${scan.id}`}>Inspect</Link>
                </Button>
              </div>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  )
}

