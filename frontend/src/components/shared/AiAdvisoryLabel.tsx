import { Sparkles } from 'lucide-react'

import { cn } from '@/lib/utils'

interface AiAdvisoryLabelProps {
  className?: string
}

export function AiAdvisoryLabel({ className }: AiAdvisoryLabelProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 text-xs font-medium text-[#a78bfa]',
        className,
      )}
    >
      <Sparkles className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>AI-assisted · advisory, not authoritative</span>
    </span>
  )
}
