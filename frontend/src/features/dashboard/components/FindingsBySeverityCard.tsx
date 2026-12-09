import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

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
  { key: 'critical', label: 'Critical', color: '#ef4444' },
  { key: 'high', label: 'High', color: '#fbbf24' },
  { key: 'medium', label: 'Medium', color: '#22d3ee' },
  { key: 'low', label: 'Low', color: '#34d399' },
  { key: 'info', label: 'Info', color: '#94a3b8' },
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
  const chartData = [
    {
      name: 'Findings',
      ...counts,
    },
  ]

  return (
    <Card className="border-[#1e293b] bg-[#0f172a]">
      <CardHeader className="flex flex-row items-center justify-between border-b border-[#1e293b] px-5 py-4">
        <CardTitle className="text-base font-semibold text-[#f8fafc]">
          Findings by Severity
        </CardTitle>
        <span className="font-mono text-xs text-[#94a3b8] tabular-nums">{total} total</span>
      </CardHeader>
      <CardContent className="space-y-5 p-5">
        <div className="h-12 w-full">
          {total === 0 ? (
            <div className="flex h-full items-center justify-center rounded-lg border border-[#1e293b] bg-[#090d16] text-xs text-[#94a3b8]">
              No findings recorded
            </div>
          ) : (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={chartData}
                layout="vertical"
                margin={{ top: 4, right: 0, bottom: 4, left: 0 }}
              >
                <XAxis type="number" hide domain={[0, total]} />
                <YAxis type="category" dataKey="name" hide />
                <Tooltip
                  cursor={false}
                  contentStyle={{
                    backgroundColor: '#090d16',
                    borderColor: '#1e293b',
                    borderRadius: '8px',
                    color: '#f8fafc',
                    fontSize: '12px',
                  }}
                />
                {SEVERITY_META.map((item) => (
                  <Bar
                    key={item.key}
                    dataKey={item.key}
                    name={item.label}
                    stackId="severity"
                    fill={item.color}
                    barSize={20}
                    isAnimationActive={false}
                  />
                ))}
              </BarChart>
            </ResponsiveContainer>
          )}
        </div>

        <ul className="space-y-2.5">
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
