import { Badge } from '@/components/ui/badge'
import type { ScanExecutionMode } from '@/types/domain'

interface ExecutionModeBadgeProps {
  mode?: ScanExecutionMode
}

const MODE_CONFIG: Record<ScanExecutionMode, { label: string; className: string }> = {
  orchestration_test: {
    label: 'Pipeline test — no security coverage',
    className: 'border-[#fbbf24]/40 bg-[#fbbf24]/15 text-[#fbbf24]',
  },
  simulation: {
    label: 'Simulation — no real testing · coverage unavailable',
    className: 'border-[#fbbf24]/40 bg-[#fbbf24]/15 text-[#fbbf24]',
  },
  real: {
    label: 'Real assessment',
    className: 'border-[#38bdf8]/40 bg-[#38bdf8]/15 text-[#38bdf8]',
  },
}

export function ExecutionModeBadge({ mode }: ExecutionModeBadgeProps) {
  if (!mode || !MODE_CONFIG[mode]) return <Badge variant="outline">Mode unavailable</Badge>
  const cfg = MODE_CONFIG[mode]
  return (
    <Badge
      variant="outline"
      className={`px-2 py-0.5 text-[10px] font-semibold tracking-wide ${cfg.className}`}
    >
      {cfg.label}
    </Badge>
  )
}
