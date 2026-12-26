import type { ReactNode } from 'react'
import { ArrowLeft, ArrowRight, Check, Loader2 } from 'lucide-react'

import { PageHeader } from '@/components/shared/PageHeader'
import { Button } from '@/components/ui/button'
import type { WizardStepSlug } from '@/features/projects/wizard/wizard-context'
import { cn } from '@/lib/utils'

const WIZARD_STEPS: Array<{ slug: WizardStepSlug; label: string; number: number }> = [
  { slug: 'details', label: 'Project Details', number: 1 },
  { slug: 'scope', label: 'Authorized Scope', number: 2 },
  { slug: 'config', label: 'Assessment Config', number: 3 },
  { slug: 'review', label: 'Review & Approve', number: 4 },
]

interface WizardShellProps {
  currentStep: WizardStepSlug
  canContinue: boolean
  isSubmitting?: boolean
  continueLabel?: string
  hideContinue?: boolean
  onBack: () => void
  onContinue: () => void
  children: ReactNode
}

export function WizardShell({
  currentStep,
  canContinue,
  isSubmitting = false,
  continueLabel = 'Continue',
  hideContinue = false,
  onBack,
  onContinue,
  children,
}: WizardShellProps) {
  const localRelease = import.meta.env.VITE_RELEASE === 'true'
  const activeIdx = WIZARD_STEPS.findIndex((s) => s.slug === currentStep)
  const stepNumber = activeIdx >= 0 ? activeIdx + 1 : 1

  return (
    <div className="space-y-6">
      <PageHeader
        title={localRelease ? 'Register Project' : 'Register Assessment Project'}
        subtitle={
          localRelease
            ? 'Create a workspace for imported evidence and reports.'
            : 'Define deployed target metadata and authorized testing boundaries.'
        }
        actions={
          !localRelease && (
            <span className="rounded-full border border-[#1e293b] bg-[#0f172a] px-3 py-1 font-mono text-xs text-[#94a3b8] tabular-nums">
              Step {stepNumber} of {WIZARD_STEPS.length}
            </span>
          )
        }
      />

      {!localRelease && (
        <nav
          aria-label="Wizard steps"
          className="rounded-xl border border-[#1e293b] bg-[#0f172a] p-4"
        >
          <ol className="grid gap-3 sm:grid-cols-4">
            {WIZARD_STEPS.map((step, index) => {
              const isCompleted = index < activeIdx
              const isCurrent = step.slug === currentStep
              return (
                <li key={step.slug} className="flex items-center gap-3">
                  <span
                    className={cn(
                      'flex h-7 w-7 shrink-0 items-center justify-center rounded-full border text-xs font-semibold tabular-nums',
                      isCurrent
                        ? 'border-[#22d3ee] bg-[#22d3ee]/15 text-[#22d3ee]'
                        : isCompleted
                          ? 'border-[#34d399] bg-[#34d399]/15 text-[#34d399]'
                          : 'border-[#1e293b] bg-[#090d16] text-[#94a3b8]',
                    )}
                  >
                    {isCompleted ? (
                      <Check className="h-3.5 w-3.5" aria-hidden="true" />
                    ) : (
                      step.number
                    )}
                  </span>
                  <span
                    className={cn(
                      'text-xs font-medium',
                      isCurrent
                        ? 'text-[#f8fafc]'
                        : isCompleted
                          ? 'text-[#34d399]'
                          : 'text-[#94a3b8]',
                    )}
                  >
                    {step.label}
                  </span>
                </li>
              )
            })}
          </ol>
        </nav>
      )}

      <div>{children}</div>

      <div className="flex items-center justify-between rounded-xl border border-[#1e293b] bg-[#0f172a] px-5 py-4">
        <Button
          type="button"
          variant="outline"
          onClick={onBack}
          disabled={isSubmitting}
          className="border-[#1e293b] bg-[#090d16] text-[#f8fafc] hover:bg-[#162033]"
        >
          <ArrowLeft className="mr-1.5 h-4 w-4" aria-hidden="true" />
          Back
        </Button>

        {!hideContinue ? (
          <Button
            type="button"
            onClick={onContinue}
            disabled={!canContinue || isSubmitting}
            className="bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90 disabled:opacity-40"
          >
            {isSubmitting ? (
              <>
                <Loader2 className="mr-1.5 h-4 w-4 animate-spin" aria-hidden="true" />
                Saving...
              </>
            ) : (
              <>
                {localRelease ? 'Create project' : continueLabel}
                <ArrowRight className="ml-1.5 h-4 w-4" aria-hidden="true" />
              </>
            )}
          </Button>
        ) : null}
      </div>
    </div>
  )
}
