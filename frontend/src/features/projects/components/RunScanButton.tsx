import { useState } from 'react'
import { Loader2, Play } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/shared/ConfirmDialog'
import { Button } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { useAuth } from '@/features/auth'
import type { AssessmentConfigFormValues } from '@/lib/zod-schemas'
import { scansService } from '@/services/scans.service'
import type { Project } from '@/types/domain'

interface RunScanButtonProps {
  project: Project
  scopeApproved: boolean
  config?: AssessmentConfigFormValues
  size?: 'sm' | 'default'
  label?: string
}

const DEFAULT_PASSIVE_CONFIG: AssessmentConfigFormValues = {
  depth: 'blackbox',
  profile: 'passive',
  modules: ['httpx', 'nuclei'],
  maxConcurrency: 4,
  maxDurationMinutes: 60,
  requestsPerSecond: 20,
}

export function RunScanButton({
  project,
  scopeApproved,
  config = DEFAULT_PASSIVE_CONFIG,
  size = 'sm',
  label = 'Run Scan',
}: RunScanButtonProps) {
  const navigate = useNavigate()
  const { currentUser } = useAuth()
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [starting, setStarting] = useState(false)

  const isHead = currentUser?.role === 'head'
  const requiresTypedConfirm = config.depth === 'deep' || config.profile === 'active'

  const launchScan = async () => {
    setStarting(true)
    try {
      const job = await scansService.start(project.id, config)
      toast.success(`Scan ${job.id} queued for ${project.name}`)
      setConfirmOpen(false)
      navigate(`/scans/${job.id}`)
    } catch {
      toast.error('Failed to launch scan')
    } finally {
      setStarting(false)
    }
  }

  if (!isHead || !scopeApproved) {
    return (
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
        <TooltipContent>
          {!isHead ? 'Head of Security role required to start scans' : 'Scope not approved'}
        </TooltipContent>
      </Tooltip>
    )
  }

  return (
    <>
      <Button
        type="button"
        size={size}
        disabled={starting}
        onClick={() => {
          if (requiresTypedConfirm) {
            setConfirmOpen(true)
          } else {
            void launchScan()
          }
        }}
        className="bg-[#22d3ee] text-xs font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
      >
        {starting ? (
          <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" aria-hidden="true" />
        ) : (
          <Play className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
        )}
        {label}
      </Button>

      {requiresTypedConfirm ? (
        <ConfirmDialog
          open={confirmOpen}
          onOpenChange={setConfirmOpen}
          title="Confirm High-Impact Assessment Launch"
          description={`You are launching a ${config.depth} / ${config.profile} assessment against ${project.name}. Confirm authorized scope before starting isolated workers.`}
          confirmText={project.name}
          confirmLabel="Launch Scan"
          destructive={false}
          loading={starting}
          onConfirm={launchScan}
        />
      ) : null}
    </>
  )
}
