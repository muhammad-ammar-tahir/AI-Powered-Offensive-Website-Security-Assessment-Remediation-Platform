import { Component, type ErrorInfo, type ReactNode } from 'react'
import { AlertTriangle, Check, Copy, RotateCcw } from 'lucide-react'
import { toast } from 'sonner'

import { Button } from '@/components/ui/button'

interface ErrorBoundaryProps {
  children: ReactNode
}

interface ErrorBoundaryState {
  hasError: boolean
  errorCode: string | null
  copied: boolean
}

function generateErrorCode(error: Error): string {
  const name = (error.name || 'ERR')
    .toUpperCase()
    .replace(/[^A-Z0-9]/g, '')
    .slice(0, 8)
  const stamp = Date.now().toString(36).toUpperCase()
  return `UI-${name}-${stamp}`
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  public state: ErrorBoundaryState = {
    hasError: false,
    errorCode: null,
    copied: false,
  }

  public static getDerivedStateFromError(error: Error): Partial<ErrorBoundaryState> {
    return {
      hasError: true,
      errorCode: generateErrorCode(error),
    }
  }

  public componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error('Unhandled application error:', error, info)
  }

  private handleReload = (): void => {
    window.location.reload()
  }

  private handleCopyCode = async (): Promise<void> => {
    if (!this.state.errorCode) return
    try {
      await navigator.clipboard.writeText(this.state.errorCode)
      this.setState({ copied: true })
      toast.success('Error code copied to clipboard')
      window.setTimeout(() => this.setState({ copied: false }), 1500)
    } catch {
      toast.error('Failed to copy error code')
    }
  }

  public render(): ReactNode {
    if (this.state.hasError) {
      return (
        <div className="flex min-h-screen flex-col items-center justify-center bg-[#090d16] p-6 text-center text-[#f8fafc]">
          <div className="w-full max-w-md rounded-xl border border-[#1e293b] bg-[#0f172a] p-6">
            <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-lg border border-[#ef4444]/40 bg-[#ef4444]/15 text-[#ef4444]">
              <AlertTriangle className="h-5 w-5" aria-hidden="true" />
            </div>
            <h1 className="mt-4 text-lg font-semibold">Something went wrong</h1>
            <p className="mt-1.5 text-sm text-[#94a3b8]">
              An unexpected interface error occurred. Reload the application or share the error code
              below with your administrator.
            </p>

            {this.state.errorCode ? (
              <div className="mt-4 flex items-center justify-center gap-2 rounded-lg border border-[#1e293b] bg-[#090d16] px-3 py-2 font-mono text-xs text-[#94a3b8]">
                <span>{this.state.errorCode}</span>
                <button
                  type="button"
                  onClick={() => void this.handleCopyCode()}
                  aria-label="Copy error code"
                  className="inline-flex h-5 w-5 items-center justify-center rounded text-[#94a3b8] transition-colors hover:text-[#22d3ee]"
                >
                  {this.state.copied ? (
                    <Check className="h-3.5 w-3.5 text-[#34d399]" aria-hidden="true" />
                  ) : (
                    <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                  )}
                </button>
              </div>
            ) : null}

            <div className="mt-5 flex items-center justify-center gap-2.5">
              <Button
                type="button"
                variant="outline"
                onClick={() => void this.handleCopyCode()}
                className="border-[#1e293b] bg-[#090d16] text-[#f8fafc] hover:bg-[#162033]"
              >
                <Copy className="mr-2 h-4 w-4" aria-hidden="true" />
                Copy error code
              </Button>
              <Button
                type="button"
                onClick={this.handleReload}
                className="bg-[#22d3ee] text-[#090d16] hover:bg-[#22d3ee]/90"
              >
                <RotateCcw className="mr-2 h-4 w-4" aria-hidden="true" />
                Reload
              </Button>
            </div>
          </div>
        </div>
      )
    }

    return this.props.children
  }
}
