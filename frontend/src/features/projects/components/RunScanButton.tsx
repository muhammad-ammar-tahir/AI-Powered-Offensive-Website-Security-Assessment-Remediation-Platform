import { useState } from 'react'
import { Loader2, Play } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/shared/ConfirmDialog'
import { Button } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import { useAuth } from '@/features/auth'
import { AssessmentConfigSchema } from '@/lib/zod-schemas'
import { scansService } from '@/services/scans.service'
import type { AssessmentConfig, Project } from '@/types/domain'

interface RunScanButtonProps {
  project: Project
  scopeApproved: boolean
  assessmentConfig?: AssessmentConfig | null
  size?: 'sm' | 'default'
  label?: string
}

export function RunScanButton({
  project,
  scopeApproved,
  assessmentConfig,
  size = 'sm',
  label = 'Run Scan',
}: RunScanButtonProps) {
  const navigate = useNavigate()
  const { currentUser } = useAuth()
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [starting, setStarting] = useState(false)

  const isHead = currentUser?.role === 'head'
  const hasConfig = Boolean(assessmentConfig)

  if (import.meta.env.VITE_RELEASE === 'true') {
    return (
      <Button asChild variant="outline" size={size}>
        <Link to={'/findings?projectId=' + encodeURIComponent(project.id)}>Review evidence</Link>
      </Button>
    )
  }

  const launchScan = async (acknowledgeRisk: boolean) => {
    const parsed = AssessmentConfigSchema.safeParse(assessmentConfig)
    if (!parsed.success) {
      toast.warning('Assessment configuration missing — re-run the wizard')
      return
    }

    setStarting(true)
    try {
      const job = await scansService.start({
        projectId: project.id,
        assessmentConfig: parsed.data,
        acknowledgeRisk,
      })
      const mode = job.execution_mode === 'simulation' ? 'Simulation' : 'Pipeline test'
      toast.success(`${mode} queued for ${project.name}. Security coverage unavailable.`)
      setConfirmOpen(false)
      navigate(`/scans/${job.id}`)
    } catch {
      toast.error('Failed to launch scan')
    } finally {
      setStarting(false)
    }
  }

  if (!isHead || !scopeApproved || !hasConfig) {
    const disabledReason = !isHead
      ? 'Head of Security role required to start scans'
      : !scopeApproved
        ? 'Scope not approved'
        : 'Assessment configuration missing — re-run the wizard'

    return (
      <TooltipProvider>
        <Tooltip>
          <TooltipTrigger asChild>
            <span className="inline-block">
              <Button
                type="button"
                size={size}
                disabled
                className="bg-[#22d3ee] text-xs font-semibold text-[#090d16] disabled:opacity-40"
              >
                <Play className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                {label}
              </Button>
            </span>
          </TooltipTrigger>
          <TooltipContent>{disabledReason}</TooltipContent>
        </Tooltip>
      </TooltipProvider>
    )
  }

  const requiresTypedConfirm =
    assessmentConfig?.depth === 'deep' || assessmentConfig?.profile === 'active'

  const handleClick = () => {
    const parsed = AssessmentConfigSchema.safeParse(assessmentConfig)
    if (!parsed.success) {
      toast.warning('Assessment configuration missing — re-run the wizard')
      return
    }
    if (requiresTypedConfirm) {
      setConfirmOpen(true)
    } else {
      void launchScan(false)
    }
  }

  return (
    <>
      <Button
        type="button"
        size={size}
        disabled={starting}
        onClick={handleClick}
        className="bg-[#22d3ee] text-xs font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
      >
        {starting ? (
          <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" aria-hidden="true" />
        ) : (
          <Play className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
        )}
        {label}
      </Button>

      {requiresTypedConfirm && assessmentConfig ? (
        <ConfirmDialog
          open={confirmOpen}
          onOpenChange={setConfirmOpen}
          title="Confirm offline pipeline test"
          description={`Confirm the ${assessmentConfig.depth} / ${assessmentConfig.profile} settings for ${project.name}. This local test uses a fake supervisor. No security assessment will run.`}
          confirmText={project.name}
          confirmLabel="Launch Scan"
          destructive={false}
          loading={starting}
          onConfirm={() => launchScan(true)}
        />
      ) : null}
    </>
  )
}
