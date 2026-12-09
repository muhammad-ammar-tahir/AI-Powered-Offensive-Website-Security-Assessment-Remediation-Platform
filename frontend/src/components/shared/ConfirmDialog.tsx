import { useState } from 'react'

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

interface ConfirmDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  description: string
  confirmText: string
  confirmLabel?: string
  cancelLabel?: string
  destructive?: boolean
  loading?: boolean
  onConfirm: () => void | Promise<void>
}

export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  confirmText,
  confirmLabel = 'Confirm',
  cancelLabel = 'Cancel',
  destructive = true,
  loading = false,
  onConfirm,
}: ConfirmDialogProps) {
  const [typedValue, setTypedValue] = useState('')
  const isMatched = typedValue === confirmText

  const handleOpenChange = (nextOpen: boolean) => {
    if (!nextOpen) {
      setTypedValue('')
    }
    onOpenChange(nextOpen)
  }

  const handleConfirm = async () => {
    if (!isMatched || loading) return
    await onConfirm()
    setTypedValue('')
  }

  return (
    <AlertDialog open={open} onOpenChange={handleOpenChange}>
      <AlertDialogContent className="border-[#1e293b] bg-[#0f172a] text-[#f8fafc]">
        <AlertDialogHeader>
          <AlertDialogTitle>{title}</AlertDialogTitle>
          <AlertDialogDescription className="text-[#94a3b8]">{description}</AlertDialogDescription>
        </AlertDialogHeader>

        <div className="space-y-2 py-2">
          <Label htmlFor="confirm-entity-input" className="text-xs text-[#94a3b8]">
            Type <span className="font-mono font-semibold text-[#f8fafc]">{confirmText}</span> to
            confirm
          </Label>
          <Input
            id="confirm-entity-input"
            value={typedValue}
            onChange={(e) => setTypedValue(e.target.value)}
            placeholder={confirmText}
            autoComplete="off"
            className="border-[#1e293b] bg-[#090d16] font-mono text-sm text-[#f8fafc] focus-visible:ring-[#22d3ee]"
          />
        </div>

        <AlertDialogFooter>
          <AlertDialogCancel
            disabled={loading}
            className="border-[#1e293b] bg-[#090d16] text-[#f8fafc] hover:bg-[#1e293b]"
          >
            {cancelLabel}
          </AlertDialogCancel>
          <AlertDialogAction
            disabled={!isMatched || loading}
            onClick={(e) => {
              e.preventDefault()
              void handleConfirm()
            }}
            className={
              destructive
                ? 'border border-[#ef4444] bg-[#ef4444]/15 text-[#ef4444] hover:bg-[#ef4444]/25 disabled:opacity-40'
                : 'bg-[#22d3ee] text-[#090d16] hover:bg-[#22d3ee]/90 disabled:opacity-40'
            }
          >
            {loading ? 'Processing...' : confirmLabel}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
