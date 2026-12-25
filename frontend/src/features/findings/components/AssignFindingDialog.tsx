import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/shared/ConfirmDialog'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { queryKeys } from '@/lib/query-keys'
import { findingsService } from '@/services/findings.service'
import type { Finding } from '@/types/domain'

interface AssignFindingDialogProps {
  finding: Finding | null
  open: boolean
  onOpenChange: (open: boolean) => void
}

export function AssignFindingDialog({ finding, open, onOpenChange }: AssignFindingDialogProps) {
  const queryClient = useQueryClient()
  const [assignee, setAssignee] = useState(finding?.assignedTo ?? 'Marcus Chen')
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  const trimmedAssignee = assignee.trim()

  const handleConfirmAssign = async () => {
    if (!finding || !trimmedAssignee) return
    setSubmitting(true)
    try {
      await findingsService.assign(finding.projectId, finding.id, trimmedAssignee)
      await queryClient.invalidateQueries({ queryKey: queryKeys.findings.all })
      toast.success(`Assigned ${finding.id} to ${trimmedAssignee}`)
      setConfirmOpen(false)
      onOpenChange(false)
    } catch {
      toast.error('Failed to assign finding')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <>
      <Dialog open={open && !confirmOpen} onOpenChange={onOpenChange}>
        <DialogContent className="border-[#1e293b] bg-[#0f172a] text-[#f8fafc]">
          <DialogHeader>
            <DialogTitle>Assign Finding to Developer</DialogTitle>
            <DialogDescription className="text-[#94a3b8]">
              Select the developer responsible for remediating{' '}
              <span className="font-mono text-[#f8fafc]">{finding?.id}</span>.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-2 py-2">
            <Label htmlFor="assignee-name-input" className="text-xs text-[#94a3b8]">
              Developer Name
            </Label>
            <Input
              id="assignee-name-input"
              value={assignee}
              onChange={(e) => setAssignee(e.target.value)}
              placeholder="e.g. Marcus Chen"
              className="border-[#1e293b] bg-[#090d16] text-sm text-[#f8fafc] focus-visible:ring-[#22d3ee]"
            />
          </div>
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
              className="border-[#1e293b] bg-[#090d16] text-[#f8fafc] hover:bg-[#162033]"
            >
              Cancel
            </Button>
            <Button
              type="button"
              disabled={!trimmedAssignee}
              onClick={() => setConfirmOpen(true)}
              className="bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
            >
              Continue
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {finding ? (
        <ConfirmDialog
          open={confirmOpen}
          onOpenChange={setConfirmOpen}
          title="Confirm Finding Assignment"
          description={`Confirm assigning "${finding.title}" to ${trimmedAssignee}.`}
          confirmText={trimmedAssignee}
          confirmLabel="Assign Developer"
          destructive
          loading={submitting}
          onConfirm={handleConfirmAssign}
        />
      ) : null}
    </>
  )
}
