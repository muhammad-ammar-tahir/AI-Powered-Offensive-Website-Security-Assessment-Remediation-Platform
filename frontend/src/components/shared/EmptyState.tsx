import type { ReactNode } from 'react'
import type { LucideIcon } from 'lucide-react'

import { cn } from '@/lib/utils'

interface EmptyStateProps {
  icon: LucideIcon
  title: string
  description: string
  action?: ReactNode
  className?: string
}

export function EmptyState({ icon: Icon, title, description, action, className }: EmptyStateProps) {
  return (
    <div
      className={cn(
        'flex flex-col items-center justify-center rounded-xl border border-[#1e293b] bg-[#0f172a] px-6 py-12 text-center',
        className,
      )}
    >
      <div className="flex h-11 w-11 items-center justify-center rounded-lg border border-[#1e293b] bg-[#090d16] text-[#94a3b8]">
        <Icon className="h-5 w-5" aria-hidden="true" />
      </div>
      <h3 className="mt-4 text-base font-semibold text-[#f8fafc]">{title}</h3>
      <p className="mt-1.5 max-w-md text-sm text-[#94a3b8]">{description}</p>
      {action ? <div className="mt-5">{action}</div> : null}
    </div>
  )
}
