import { Pie, PieChart, ResponsiveContainer } from 'recharts'

import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import type { Finding, FindingSeverity } from '@/types/domain'

interface FindingsBySeverityCardProps {
  findings: Finding[]
}

const SEVERITY_META: Array<{
  key: FindingSeverity
  label: string
  color: string
}> = [
  { key: 'critical', label: 'Critical', color: 'var(--accent-red)' },
  { key: 'high', label: 'High', color: 'var(--accent-amber)' },
  { key: 'medium', label: 'Medium', color: 'var(--accent-cyan)' },
  { key: 'low', label: 'Low', color: 'var(--accent-emerald)' },
  { key: 'info', label: 'Info', color: 'var(--text-secondary)' },
]

export function FindingsBySeverityCard({ findings }: FindingsBySeverityCardProps) {
  const counts: Record<FindingSeverity, number> = {
    critical: 0,
    high: 0,
    medium: 0,
    low: 0,
    info: 0,
  }

  for (const finding of findings) {
    counts[finding.severity] += 1
  }

  const total = findings.length
  const chartData = SEVERITY_META.map(({ key, label, color }) => ({
    name: label,
    count: counts[key],
    fill: color,
  })).filter((entry) => entry.count > 0)
  return (
    <Card className="h-full gap-0 py-0">
      <CardHeader className="border-b px-5 py-4">
        <CardTitle>Findings by Severity</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-1 flex-wrap items-center justify-evenly gap-6 p-5">
        {total === 0 ? (
          <p className="text-sm text-muted-foreground">No findings recorded</p>
        ) : (
          <div className="relative size-40">
            <div className="absolute inset-0 grid place-content-center text-center">
              <span className="font-mono text-3xl font-semibold">{total}</span>
              <span className="text-xs text-muted-foreground">Total findings</span>
            </div>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart accessibilityLayer={false}>
                <Pie
                  data={chartData}
                  dataKey="count"
                  innerRadius="75%"
                  outerRadius="98%"
                  startAngle={90}
                  endAngle={-270}
                  paddingAngle={3}
                  stroke="none"
                  isAnimationActive={false}
                />
              </PieChart>
            </ResponsiveContainer>
          </div>
        )}
        <ul className="min-w-32 flex-1 space-y-3">
          {SEVERITY_META.map((item) => {
            const count = counts[item.key]
            return (
              <li key={item.key} className="flex items-center justify-between text-xs">
                <span className="flex items-center gap-2 text-[#f8fafc]">
                  <span
                    className="h-2.5 w-2.5 rounded-full"
                    style={{ backgroundColor: item.color }}
                    aria-hidden="true"
                  />
                  {item.label}
                </span>
                <span className="font-mono font-medium text-[#94a3b8] tabular-nums">{count}</span>
              </li>
            )
          })}
        </ul>
      </CardContent>
    </Card>
  )
}
