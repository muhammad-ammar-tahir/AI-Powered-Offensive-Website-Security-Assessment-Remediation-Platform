import { useState } from 'react'
import { Check, Copy } from 'lucide-react'
import { toast } from 'sonner'

import { cn } from '@/lib/utils'

interface CopyableIdProps {
  value: string
  label?: string
  className?: string
}

export function CopyableId({ value, label, className }: CopyableIdProps) {
  const [copied, setCopied] = useState(false)

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(value)
      setCopied(true)
      toast.success(label ? `${label} copied to clipboard` : 'Copied to clipboard')
      window.setTimeout(() => setCopied(false), 1500)
    } catch {
      toast.error('Failed to copy to clipboard')
    }
  }

  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-md border border-[#1e293b] bg-[#090d16] px-2 py-0.5 font-mono text-xs text-[#f8fafc] tabular-nums',
        className,
      )}
    >
      <span className="truncate">{value}</span>
      <button
        type="button"
        onClick={() => void handleCopy()}
        aria-label={`Copy ${label ?? value}`}
        className="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded text-[#94a3b8] transition-colors hover:text-[#22d3ee] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#22d3ee]"
      >
        {copied ? (
          <Check className="h-3 w-3 text-[#34d399]" aria-hidden="true" />
        ) : (
          <Copy className="h-3 w-3" aria-hidden="true" />
        )}
      </button>
    </span>
  )
}
