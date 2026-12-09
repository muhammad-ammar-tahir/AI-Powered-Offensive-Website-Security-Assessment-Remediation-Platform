import { cn } from '@/lib/utils'

export type ConfidenceLevel = 'Confirmed' | 'Potential' | 'Informational'

interface ConfidenceBadgeProps {
  confidence: ConfidenceLevel
  className?: string
}

const CONFIDENCE_CLASSES: Record<ConfidenceLevel, string> = {
  Confirmed: 'border border-solid border-[#22d3ee]/40 bg-[#22d3ee]/15 text-[#22d3ee]',
  Potential: 'border border-dashed border-[#fbbf24]/60 bg-transparent text-[#fbbf24]',
  Informational: 'border border-solid border-[#1e293b] bg-[#162033] text-[#94a3b8]',
}

export function ConfidenceBadge({ confidence, className }: ConfidenceBadgeProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium',
        CONFIDENCE_CLASSES[confidence],
        className,
      )}
    >
      {confidence}
    </span>
  )
}
