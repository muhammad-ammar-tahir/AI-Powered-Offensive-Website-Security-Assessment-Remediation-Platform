import { cn } from '@/lib/utils'
import type { SeverityLevel } from '@/lib/formatters'

interface SeverityBadgeProps {
  severity: SeverityLevel
  className?: string
}

const SEVERITY_CONFIG: Record<SeverityLevel, { label: string; classes: string; dot: string }> = {
  critical: {
    label: 'Critical',
    classes: 'border-[#ef4444]/40 bg-[#ef4444]/15 text-[#ef4444]',
    dot: 'bg-[#ef4444]',
  },
  high: {
    label: 'High',
    classes: 'border-[#fbbf24]/40 bg-[#fbbf24]/15 text-[#fbbf24]',
    dot: 'bg-[#fbbf24]',
  },
  medium: {
    label: 'Medium',
    classes: 'border-[#22d3ee]/40 bg-[#22d3ee]/15 text-[#22d3ee]',
    dot: 'bg-[#22d3ee]',
  },
  low: {
    label: 'Low',
    classes: 'border-[#34d399]/40 bg-[#34d399]/15 text-[#34d399]',
    dot: 'bg-[#34d399]',
  },
  info: {
    label: 'Info',
    classes: 'border-[#334155] bg-[#162033] text-[#94a3b8]',
    dot: 'bg-[#94a3b8]',
  },
}

export function SeverityBadge({ severity, className }: SeverityBadgeProps) {
  const config = SEVERITY_CONFIG[severity]
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium tracking-wide',
        config.classes,
        className,
      )}
    >
      <span className={cn('h-1.5 w-1.5 rounded-full', config.dot)} aria-hidden="true" />
      {config.label}
    </span>
  )
}
