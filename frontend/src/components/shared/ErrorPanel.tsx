import { AlertTriangle, RotateCcw } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { getErrorMessage } from '@/lib/errors'

interface ErrorPanelProps {
  title?: string
  code?: string
  error?: unknown
  onRetry: () => void
}

export function ErrorPanel({
  title = 'Unable to load data',
  code,
  error,
  onRetry,
}: ErrorPanelProps) {
  const detail = error ? getErrorMessage(error) : null

  return (
    <div
      role="alert"
      className="flex flex-col items-center justify-center rounded-xl border border-[#ef4444]/40 bg-[#0f172a] px-6 py-10 text-center"
    >
      <div className="flex h-11 w-11 items-center justify-center rounded-lg border border-[#ef4444]/40 bg-[#ef4444]/15 text-[#ef4444]">
        <AlertTriangle className="h-5 w-5" aria-hidden="true" />
      </div>
      <h2 className="mt-4 text-base font-semibold text-[#f8fafc]">{title}</h2>
      {detail ? <p className="mt-1 text-xs text-[#94a3b8]">{detail}</p> : null}
      {code ? <p className="mt-1 font-mono text-xs text-[#94a3b8]">{code}</p> : null}
      <Button
        type="button"
        onClick={onRetry}
        className="mt-5 bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
      >
        <RotateCcw className="mr-1.5 h-4 w-4" aria-hidden="true" />
        Retry
      </Button>
    </div>
  )
}

