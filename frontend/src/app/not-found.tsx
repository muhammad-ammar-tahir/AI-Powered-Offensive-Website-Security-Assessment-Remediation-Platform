import { FileQuestion } from 'lucide-react'
import { Link } from 'react-router-dom'

import { Button } from '@/components/ui/button'

export function NotFoundPage() {
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center p-6 text-center">
      <div className="w-full max-w-md rounded-xl border border-[#1e293b] bg-[#0f172a] p-6">
        <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-lg border border-[#1e293b] bg-[#090d16] text-[#22d3ee]">
          <FileQuestion className="h-5 w-5" aria-hidden="true" />
        </div>
        <p className="mt-4 font-mono text-xs font-medium uppercase tracking-wider text-[#22d3ee]">
          404 · Not Found
        </p>
        <h1 className="mt-1.5 text-lg font-semibold text-[#f8fafc]">Page not found</h1>
        <p className="mt-1.5 text-sm text-[#94a3b8]">
          The requested assessment route does not exist or has moved.
        </p>
        <Button
          asChild
          className="mt-5 bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
        >
          <Link to="/dashboard">Return to Dashboard</Link>
        </Button>
      </div>
    </div>
  )
}
