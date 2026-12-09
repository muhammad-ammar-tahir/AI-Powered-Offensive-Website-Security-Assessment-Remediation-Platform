import { cn } from '@/lib/utils'

export type ScanStatus = 'running' | 'queued' | 'completed' | 'failed' | 'aborted'

interface StatusPillProps {
  status: ScanStatus
  pulse?: boolean
  className?: string
}

const STATUS_CONFIG: Record<ScanStatus, { label: string; classes: string; dot: string }> = {
  running: {
    label: 'Running',
    classes: 'border-[#22d3ee]/40 bg-[#22d3ee]/15 text-[#22d3ee]',
    dot: 'bg-[#22d3ee]',
  },
  queued: {
    label: 'Queued',
    classes: 'border-[#fbbf24]/40 bg-[#fbbf24]/15 text-[#fbbf24]',
    dot: 'bg-[#fbbf24]',
  },
  completed: {
    label: 'Completed',
    classes: 'border-[#34d399]/40 bg-[#34d399]/15 text-[#34d399]',
    dot: 'bg-[#34d399]',
  },
  failed: {
    label: 'Failed',
    classes: 'border-[#ef4444]/40 bg-[#ef4444]/15 text-[#ef4444]',
    dot: 'bg-[#ef4444]',
  },
  aborted: {
    label: 'Aborted',
    classes: 'border-[#334155] bg-[#162033] text-[#94a3b8]',
    dot: 'bg-[#94a3b8]',
  },
}

export function StatusPill({ status, pulse = true, className }: StatusPillProps) {
  const config = STATUS_CONFIG[status]
  const shouldPulse = status === 'running' && pulse

  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium',
        config.classes,
        className,
      )}
    >
      <span className="relative flex h-2 w-2" aria-hidden="true">
        {shouldPulse && (
          <span
            className={cn(
              'absolute inline-flex h-full w-full animate-ping rounded-full opacity-75',
              config.dot,
            )}
          />
        )}
        <span className={cn('relative inline-flex h-2 w-2 rounded-full', config.dot)} />
      </span>
      {config.label}
    </span>
  )
}
