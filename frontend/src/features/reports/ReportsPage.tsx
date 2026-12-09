import { useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  Download,
  FileCode2,
  FileText,
  Loader2,
  Plus,
  RotateCcw,
} from 'lucide-react'
import { toast } from 'sonner'

import { EmptyState } from '@/components/shared/EmptyState'
import { LoadingSkeleton } from '@/components/shared/LoadingSkeleton'
import { PageHeader } from '@/components/shared/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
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
import { queryKeys } from '@/lib/query-keys'
import { cn } from '@/lib/utils'
import { isDemo } from '@/mocks/demo-data'
import { projectsService } from '@/services/projects.service'
import { reportsService } from '@/services/reports.service'
import type { FindingSeverity, Report, ReportFormat, ReportType } from '@/types/domain'

const SEVERITY_COLORS: Record<FindingSeverity, string> = {
  critical: '#ef4444',
  high: '#fbbf24',
  medium: '#22d3ee',
  low: '#34d399',
  info: '#94a3b8',
}

function SeverityMiniBar({ counts }: { counts?: Record<FindingSeverity, number> }) {
  if (!counts) return <span className="text-xs text-[#94a3b8]">—</span>
  const entries = (Object.keys(SEVERITY_COLORS) as FindingSeverity[]).map((sev) => ({
    sev,
    count: counts[sev] ?? 0,
    color: SEVERITY_COLORS[sev],
  }))
  const total = entries.reduce((sum, e) => sum + e.count, 0)
  if (total === 0) return <span className="text-xs text-[#94a3b8]">0</span>

  return (
    <div
      className="flex h-2 w-24 overflow-hidden rounded-full bg-[#090d16]"
      title={`${total} findings`}
    >
      {entries.map((e) =>
        e.count > 0 ? (
          <div
            key={e.sev}
            style={{
              width: `${(e.count / total) * 100}%`,
              backgroundColor: e.color,
            }}
          />
        ) : null,
      )}
    </div>
  )
}

export function ReportsPage() {
  const queryClient = useQueryClient()
  const [selectedReportId, setSelectedReportId] = useState<string | null>(null)
  const [generateOpen, setGenerateOpen] = useState(false)
  const [generating, setGenerating] = useState(false)

  const [newTitle, setNewTitle] = useState('')
  const [newType, setNewType] = useState<ReportType>('executive')
  const [newProjectId, setNewProjectId] = useState('prj-auth-gw')
  const [newDateRange, setNewDateRange] = useState('2026-11-15 to 2026-12-09')

  const reportsQuery = useQuery({
    queryKey: queryKeys.reports.list(),
    queryFn: () => reportsService.list(),
    refetchInterval: (query) =>
      query.state.data?.some((r) => r.status === 'generating') ? 3000 : false,
  })

  const projectsQuery = useQuery({
    queryKey: queryKeys.projects.list(),
    queryFn: () => projectsService.list(),
  })

  const reports = useMemo(() => reportsQuery.data ?? [], [reportsQuery.data])
  const projects = useMemo(() => projectsQuery.data ?? [], [projectsQuery.data])
  const projectNames = useMemo(() => new Map(projects.map((p) => [p.id, p.name])), [projects])

  const selectedReport: Report | undefined =
    reports.find((r) => r.id === selectedReportId) ?? reports[0]

  const handleDownload = (report: Report, format: ReportFormat) => {
    if (report.status !== 'ready') return
    if (isDemo) {
      toast.success(`Prepared ${format.toUpperCase()} download for "${report.title}" (DEMO)`)
      return
    }
    const url = reportsService.getDownloadUrl(report.id, format)
    window.open(url, '_blank', 'noopener,noreferrer')
  }

  const handleGenerate = async () => {
    if (!newTitle.trim()) return
    setGenerating(true)
    try {
      const created = await reportsService.generate({
        projectId: newProjectId,
        type: newType,
        title: newTitle.trim(),
        dateRange: newDateRange.trim() || 'Last 30 days',
      })
      queryClient.setQueryData<Report[]>(queryKeys.reports.list(), (prev) =>
        prev ? [created, ...prev] : [created],
      )
      setSelectedReportId(created.id)
      toast.success(`Report "${created.title}" queued for generation`)
      setGenerateOpen(false)
      setNewTitle('')
    } catch {
      toast.error('Failed to queue report generation')
    } finally {
      setGenerating(false)
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Reports"
        subtitle="Executive and technical assessment reports"
        actions={
          <>
            {isDemo ? (
              <Badge className="border border-[#ef4444]/40 bg-[#ef4444]/15 px-2.5 py-1 text-xs font-semibold uppercase tracking-wider text-[#ef4444]">
                DEMO
              </Badge>
            ) : null}
            <Button
              type="button"
              onClick={() => setGenerateOpen(true)}
              className="bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
            >
              <Plus className="mr-1.5 h-4 w-4" aria-hidden="true" />
              Generate Report
            </Button>
          </>
        }
      />

      {reportsQuery.isLoading ? (
        <div className="grid gap-5 lg:grid-cols-12">
          <div className="lg:col-span-8">
            <LoadingSkeleton variant="table-row" count={4} columns={6} />
          </div>
          <div className="lg:col-span-4">
            <LoadingSkeleton variant="card" count={1} />
          </div>
        </div>
      ) : reportsQuery.error ? (
        <div
          role="alert"
          className="flex flex-col items-center justify-center rounded-xl border border-[#ef4444]/40 bg-[#0f172a] px-6 py-10 text-center"
        >
          <AlertTriangle className="h-6 w-6 text-[#ef4444]" aria-hidden="true" />
          <h2 className="mt-3 text-base font-semibold text-[#f8fafc]">Failed to load reports</h2>
          <p className="mt-1 font-mono text-xs text-[#94a3b8]">REPORTS_FETCH_FAILED</p>
          <Button
            type="button"
            onClick={() => void reportsQuery.refetch()}
            className="mt-4 bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
          >
            <RotateCcw className="mr-1.5 h-4 w-4" aria-hidden="true" />
            Retry
          </Button>
        </div>
      ) : reports.length === 0 ? (
        <EmptyState
          icon={FileText}
          title="No reports generated yet"
          description="Generate an executive summary or technical dossier from completed assessments."
          action={
            <Button
              type="button"
              onClick={() => setGenerateOpen(true)}
              className="bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
            >
              Generate Report
            </Button>
          }
        />
      ) : (
        <div className="grid gap-5 lg:grid-cols-12">
          <div className="overflow-hidden rounded-xl border border-[#1e293b] bg-[#0f172a] lg:col-span-8">
            <Table>
              <TableHeader>
                <TableRow className="border-[#1e293b] hover:bg-transparent">
                  <TableHead className="px-4 text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                    Report
                  </TableHead>
                  <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                    Type
                  </TableHead>
                  <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                    Project
                  </TableHead>
                  <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                    Date Range
                  </TableHead>
                  <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                    Severity
                  </TableHead>
                  <TableHead className="text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                    Status
                  </TableHead>
                  <TableHead className="px-4 text-right text-[11px] font-semibold uppercase tracking-wider text-[#94a3b8]">
                    Formats
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {reports.map((report) => {
                  const isSelected = selectedReport?.id === report.id
                  const isGenerating = report.status === 'generating'
                  return (
                    <TableRow
                      key={report.id}
                      onClick={() => setSelectedReportId(report.id)}
                      className={cn(
                        'cursor-pointer border-[#1e293b]',
                        isSelected ? 'bg-[#162033]/70' : 'hover:bg-[#162033]/40',
                      )}
                    >
                      <TableCell className="px-4 py-3.5 font-medium text-[#f8fafc]">
                        {report.title}
                      </TableCell>
                      <TableCell>
                        <Badge
                          variant="outline"
                          className={
                            report.type === 'executive'
                              ? 'border-[#a78bfa]/40 bg-[#a78bfa]/15 text-[11px] capitalize text-[#a78bfa]'
                              : 'border-[#22d3ee]/40 bg-[#22d3ee]/15 text-[11px] capitalize text-[#22d3ee]'
                          }
                        >
                          {report.type}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-xs text-[#94a3b8]">
                        {projectNames.get(report.projectId) ?? report.projectId}
                      </TableCell>
                      <TableCell className="font-mono text-xs text-[#94a3b8]">
                        {report.dateRange}
                      </TableCell>
                      <TableCell>
                        <SeverityMiniBar counts={report.severityCounts} />
                      </TableCell>
                      <TableCell>
                        {isGenerating ? (
                          <div className="w-28 space-y-1">
                            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#22d3ee]">
                              <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
                              Generating
                            </span>
                            <div className="h-1 w-full overflow-hidden rounded-full bg-[#090d16]">
                              <div
                                className="h-full rounded-full bg-[#22d3ee]"
                                style={{ width: `${report.progress ?? 35}%` }}
                              />
                            </div>
                          </div>
                        ) : report.status === 'ready' ? (
                          <Badge
                            variant="outline"
                            className="border-[#34d399]/40 bg-[#34d399]/15 text-[11px] text-[#34d399]"
                          >
                            Ready
                          </Badge>
                        ) : (
                          <Badge
                            variant="outline"
                            className="border-[#ef4444]/40 bg-[#ef4444]/15 text-[11px] text-[#ef4444]"
                          >
                            Failed
                          </Badge>
                        )}
                      </TableCell>
                      <TableCell className="px-4 text-right" onClick={(e) => e.stopPropagation()}>
                        <div className="inline-flex items-center gap-1.5">
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            disabled={report.status !== 'ready'}
                            onClick={() => handleDownload(report, 'html')}
                            className="h-7 border-[#1e293b] bg-[#090d16] px-2 text-[11px] text-[#f8fafc] hover:bg-[#162033] disabled:opacity-40"
                          >
                            <FileCode2 className="mr-1 h-3 w-3" aria-hidden="true" />
                            HTML
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            disabled={report.status !== 'ready'}
                            onClick={() => handleDownload(report, 'pdf')}
                            className="h-7 border-[#1e293b] bg-[#090d16] px-2 text-[11px] text-[#f8fafc] hover:bg-[#162033] disabled:opacity-40"
                          >
                            <FileText className="mr-1 h-3 w-3" aria-hidden="true" />
                            PDF
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </div>

          <Card className="border-[#1e293b] bg-[#0f172a] lg:col-span-4">
            <CardHeader className="border-b border-[#1e293b] px-5 py-4">
              <CardTitle className="text-sm font-semibold text-[#f8fafc]">Report Preview</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4 p-5">
              {selectedReport ? (
                <>
                  <div className="space-y-3 rounded-lg border border-[#1e293b] bg-[#090d16] p-4">
                    <div className="flex items-center justify-between">
                      <Badge
                        variant="outline"
                        className={
                          selectedReport.type === 'executive'
                            ? 'border-[#a78bfa]/40 bg-[#a78bfa]/15 text-[10px] uppercase text-[#a78bfa]'
                            : 'border-[#22d3ee]/40 bg-[#22d3ee]/15 text-[10px] uppercase text-[#22d3ee]'
                        }
                      >
                        {selectedReport.type}
                      </Badge>
                      <span className="font-mono text-[11px] text-[#94a3b8]">
                        {selectedReport.dateRange}
                      </span>
                    </div>
                    <h3 className="text-sm font-semibold text-[#f8fafc]">{selectedReport.title}</h3>
                    <p className="text-xs leading-relaxed text-[#94a3b8]">
                      {selectedReport.summarySnippet ??
                        'Normalized assessment summary and redacted scanner evidence.'}
                    </p>
                    <div className="pt-1">
                      <p className="mb-1.5 text-[11px] font-medium text-[#94a3b8]">
                        Severity Distribution
                      </p>
                      <SeverityMiniBar counts={selectedReport.severityCounts} />
                    </div>
                  </div>

                  <Button
                    type="button"
                    variant="ghost"
                    disabled={selectedReport.status !== 'ready'}
                    onClick={() => handleDownload(selectedReport, 'pdf')}
                    className="w-full border border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033] disabled:opacity-40"
                  >
                    <Download className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                    Download PDF
                  </Button>
                </>
              ) : null}
            </CardContent>
          </Card>
        </div>
      )}

      <Dialog open={generateOpen} onOpenChange={setGenerateOpen}>
        <DialogContent className="border-[#1e293b] bg-[#0f172a] text-[#f8fafc]">
          <DialogHeader>
            <DialogTitle>Generate Assessment Report</DialogTitle>
            <DialogDescription className="text-[#94a3b8]">
              Compile normalized scanner findings and redacted evidence into an exportable report.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4 py-2">
            <div className="space-y-1.5">
              <Label htmlFor="rep-title" className="text-xs text-[#f8fafc]">
                Report Title
              </Label>
              <Input
                id="rep-title"
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                placeholder="e.g. Q4 External Security Assessment"
                className="border-[#1e293b] bg-[#090d16] text-sm text-[#f8fafc]"
              />
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label className="text-xs text-[#f8fafc]">Report Type</Label>
                <Select value={newType} onValueChange={(v) => setNewType(v as ReportType)}>
                  <SelectTrigger className="border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc]">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent className="border-[#1e293b] bg-[#0f172a] text-[#f8fafc]">
                    <SelectItem value="executive">Executive</SelectItem>
                    <SelectItem value="technical">Technical</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1.5">
                <Label className="text-xs text-[#f8fafc]">Project</Label>
                <Select value={newProjectId} onValueChange={setNewProjectId}>
                  <SelectTrigger className="border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc]">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent className="border-[#1e293b] bg-[#0f172a] text-[#f8fafc]">
                    {projects.map((p) => (
                      <SelectItem key={p.id} value={p.id}>
                        {p.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="rep-range" className="text-xs text-[#f8fafc]">
                Date Range
              </Label>
              <Input
                id="rep-range"
                value={newDateRange}
                onChange={(e) => setNewDateRange(e.target.value)}
                className="border-[#1e293b] bg-[#090d16] font-mono text-xs text-[#f8fafc]"
              />
            </div>
          </div>
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => setGenerateOpen(false)}
              className="border-[#1e293b] bg-[#090d16] text-[#f8fafc]"
            >
              Cancel
            </Button>
            <Button
              type="button"
              disabled={!newTitle.trim() || generating}
              onClick={() => void handleGenerate()}
              className="bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
            >
              {generating ? 'Queueing...' : 'Generate'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
