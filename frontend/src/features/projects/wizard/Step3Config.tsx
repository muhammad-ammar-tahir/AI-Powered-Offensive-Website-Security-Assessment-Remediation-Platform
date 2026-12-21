import { useEffect, useState } from 'react'
import { zodResolver } from '@hookform/resolvers/zod'
import { AlertTriangle, Check, Eye, Layers, Minus, Plus } from 'lucide-react'
import { Controller, useForm } from 'react-hook-form'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { Switch } from '@/components/ui/switch'
import { SCANNER_MODULE_GROUPS } from '@/features/projects/wizard/scanner-modules'
import { configSaveError, useWizard } from '@/features/projects/wizard/wizard-context'
import { AssessmentConfigSchema, type AssessmentConfigValues } from '@/lib/zod-schemas'
import { cn } from '@/lib/utils'

interface Step3ConfigProps {
  onSaved?: () => void
  onValidityChange?: (valid: boolean) => void
  registerSubmitHandler?: (handler: () => Promise<boolean>) => void
}

export function Step3Config({
  onValidityChange,
  registerSubmitHandler,
  onSaved,
}: Step3ConfigProps) {
  const { state, setConfig, setImpactAcknowledged, saveConfig, discardDraft } = useWizard()
  const [saving, setSaving] = useState(false)
  const [failed, setFailed] = useState<ReturnType<typeof configSaveError> | null>(null)

  const {
    control,
    watch,
    setValue,
    handleSubmit,
    formState: { errors, isValid },
  } = useForm<AssessmentConfigValues>({
    resolver: zodResolver(AssessmentConfigSchema),
    mode: 'onChange',
    defaultValues: state.config,
  })

  const depth = watch('depth')
  const profile = watch('profile')
  const modules = watch('modules')
  const concurrency = watch('concurrency')
  const durationSeconds = watch('durationSeconds')
  const rateLimit = watch('rateLimit')

  const requiresApprovalAck = profile === 'active' || depth === 'deep'

  useEffect(() => {
    const canProceed = isValid && (!requiresApprovalAck || state.impactAcknowledged)
    onValidityChange?.(canProceed)
  }, [isValid, requiresApprovalAck, state.impactAcknowledged, onValidityChange])

  useEffect(() => {
    const subscription = watch((values) => {
      setConfig({
        depth: values.depth ?? 'blackbox',
        profile: values.profile ?? 'passive',
        modules: (values.modules ?? []).filter((m): m is string => Boolean(m)),
        concurrency: values.concurrency ?? 4,
        durationSeconds: values.durationSeconds ?? 3600,
        rateLimit: values.rateLimit ?? 20,
      })
    })
    return () => subscription.unsubscribe()
  }, [watch, setConfig])

  useEffect(() => {
    registerSubmitHandler?.(async () => {
      if (requiresApprovalAck && !state.impactAcknowledged) return false
      let ok = false
      await handleSubmit(async (values) => {
        setConfig(values)
        ok = true
      })()
      return ok
    })
  }, [
    handleSubmit,
    registerSubmitHandler,
    requiresApprovalAck,
    setConfig,
    state.impactAcknowledged,
  ])

  const save = handleSubmit(async (values) => {
    if (!state.projectId || saving || (requiresApprovalAck && !state.impactAcknowledged)) return
    setSaving(true)
    try {
      await saveConfig(state.projectId, values)
      onSaved?.()
    } catch (error) {
      setFailed(configSaveError(error))
    } finally {
      setSaving(false)
    }
  })

  const toggleModule = (id: string, checked: boolean) => {
    const next = checked ? Array.from(new Set([...modules, id])) : modules.filter((m) => m !== id)
    setValue('modules', next, { shouldValidate: true })
  }

  return (
    <fieldset disabled={saving} className="grid gap-5 lg:grid-cols-12">
      <div className="space-y-5 lg:col-span-8">
        <Card className="border-[#1e293b] bg-[#0f172a]">
          <CardHeader className="border-b border-[#1e293b] px-5 py-4">
            <CardTitle className="text-base font-semibold text-[#f8fafc]">
              Assessment Depth
            </CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4 p-5 sm:grid-cols-2">
            <button
              type="button"
              aria-pressed={depth === 'blackbox'}
              onClick={() => setValue('depth', 'blackbox', { shouldValidate: true })}
              className={cn(
                'relative flex flex-col items-start rounded-xl border p-4 text-left transition-colors',
                depth === 'blackbox'
                  ? 'border-[#22d3ee] bg-[#22d3ee]/10'
                  : 'border-[#1e293b] bg-[#090d16] hover:border-[#334155]',
              )}
            >
              <div className="flex w-full items-center justify-between">
                <Eye className="h-5 w-5 text-[#22d3ee]" aria-hidden="true" />
                {depth === 'blackbox' ? (
                  <Check className="h-4 w-4 text-[#22d3ee]" aria-hidden="true" />
                ) : null}
              </div>
              <p className="mt-3 text-sm font-semibold text-[#f8fafc]">Black-box</p>
              <p className="mt-1 text-xs text-[#94a3b8]">
                URL and externally observable services only
              </p>
              <Badge
                variant="outline"
                className="mt-3 border-[#34d399]/40 bg-[#34d399]/10 text-[10px] text-[#34d399]"
              >
                Passive default
              </Badge>
            </button>

            <button
              type="button"
              aria-pressed={depth === 'deep'}
              onClick={() => setValue('depth', 'deep', { shouldValidate: true })}
              className={cn(
                'relative flex flex-col items-start rounded-xl border p-4 text-left transition-colors',
                depth === 'deep'
                  ? 'border-[#22d3ee] bg-[#22d3ee]/10'
                  : 'border-[#1e293b] bg-[#090d16] hover:border-[#334155]',
              )}
            >
              <div className="flex w-full items-center justify-between">
                <Layers className="h-5 w-5 text-[#fbbf24]" aria-hidden="true" />
                {depth === 'deep' ? (
                  <Check className="h-4 w-4 text-[#22d3ee]" aria-hidden="true" />
                ) : null}
              </div>
              <p className="mt-3 text-sm font-semibold text-[#f8fafc]">Deep Assessment</p>
              <p className="mt-1 text-xs text-[#94a3b8]">
                URL + source repo, API spec, test accounts
              </p>
              <Badge
                variant="outline"
                className="mt-3 border-[#fbbf24]/40 bg-[#fbbf24]/10 text-[10px] text-[#fbbf24]"
              >
                Requires approval
              </Badge>
            </button>
          </CardContent>
        </Card>

        <Card className="border-[#1e293b] bg-[#0f172a]">
          <CardHeader className="border-b border-[#1e293b] px-5 py-4">
            <CardTitle className="text-base font-semibold text-[#f8fafc]">Scan Profile</CardTitle>
          </CardHeader>
          <CardContent className="p-5">
            <Controller
              name="profile"
              control={control}
              render={({ field }) => (
                <RadioGroup
                  value={field.value}
                  onValueChange={field.onChange}
                  className="space-y-3"
                >
                  <label className="flex cursor-pointer items-start gap-3 rounded-lg border border-[#1e293b] bg-[#090d16] p-3.5 hover:border-[#334155]">
                    <RadioGroupItem value="passive" id="profile-passive" className="mt-0.5" />
                    <div>
                      <p className="text-sm font-medium text-[#f8fafc]">Passive</p>
                      <p className="text-xs text-[#94a3b8]">
                        safe checks, rate-limited, non-destructive
                      </p>
                    </div>
                  </label>

                  <label className="flex cursor-pointer items-start gap-3 rounded-lg border border-[#1e293b] bg-[#090d16] p-3.5 hover:border-[#334155]">
                    <RadioGroupItem value="active" id="profile-active" className="mt-0.5" />
                    <div>
                      <p className="text-sm font-medium text-[#f8fafc]">Active</p>
                      <p className="text-xs text-[#fbbf24]">requires explicit approval</p>
                    </div>
                  </label>

                  <label className="flex cursor-pointer items-start gap-3 rounded-lg border border-[#1e293b] bg-[#090d16] p-3.5 hover:border-[#334155]">
                    <RadioGroupItem value="custom" id="profile-custom" className="mt-0.5" />
                    <div>
                      <p className="text-sm font-medium text-[#f8fafc]">Custom</p>
                      <p className="text-xs text-[#94a3b8]">
                        Manually select scanner modules and worker thresholds
                      </p>
                    </div>
                  </label>
                </RadioGroup>
              )}
            />
          </CardContent>
        </Card>

        <Card className="border-[#1e293b] bg-[#0f172a]">
          <CardHeader className="border-b border-[#1e293b] px-5 py-4">
            <CardTitle className="text-base font-semibold text-[#f8fafc]">
              Scanner Modules
            </CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4 p-5 sm:grid-cols-2">
            {SCANNER_MODULE_GROUPS.map((group) => {
              const GroupIcon = group.icon
              return (
                <div
                  key={group.group}
                  className="rounded-lg border border-[#1e293b] bg-[#090d16] p-3.5"
                >
                  <p className="mb-2.5 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#94a3b8]">
                    <GroupIcon className="h-3.5 w-3.5 text-[#22d3ee]" aria-hidden="true" />
                    {group.group}
                  </p>
                  <div className="space-y-2.5">
                    {group.modules.map((mod) => {
                      const checked = modules.includes(mod.id)
                      return (
                        <div key={mod.id} className="flex items-center justify-between gap-2">
                          <Label
                            htmlFor={`module-${mod.id}`}
                            className="flex cursor-pointer items-center gap-2 text-xs font-medium text-[#f8fafc]"
                          >
                            <GroupIcon className="h-3.5 w-3.5 text-[#94a3b8]" aria-hidden="true" />
                            {mod.name}
                          </Label>
                          <Switch
                            id={`module-${mod.id}`}
                            checked={checked}
                            onCheckedChange={(val) => toggleModule(mod.id, val)}
                          />
                        </div>
                      )
                    })}
                  </div>
                </div>
              )
            })}
            {errors.modules ? (
              <p role="alert" className="text-xs text-[#ef4444] sm:col-span-2">
                {errors.modules.message}
              </p>
            ) : null}
          </CardContent>
        </Card>

        {requiresApprovalAck ? (
          <div
            role="alert"
            className="space-y-3 rounded-xl border border-[#fbbf24]/50 bg-[#fbbf24]/10 p-4"
          >
            <div className="flex items-start gap-2.5 text-sm font-medium text-[#fbbf24]">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <span>This configuration requires Head approval before launch</span>
            </div>
            <div className="flex items-center gap-2.5">
              <Checkbox
                id="impact-ack"
                checked={state.impactAcknowledged}
                onCheckedChange={(checked) => setImpactAcknowledged(checked === true)}
                className="border-[#fbbf24]/60 data-[state=checked]:border-[#fbbf24] data-[state=checked]:bg-[#fbbf24] data-[state=checked]:text-[#090d16]"
              />
              <Label htmlFor="impact-ack" className="cursor-pointer text-xs text-[#fde68a]">
                I understand the impact scope
              </Label>
            </div>
          </div>
        ) : null}
      </div>

      <div className="lg:col-span-4">
        <Card className="border-[#1e293b] bg-[#0f172a]">
          <CardHeader className="border-b border-[#1e293b] px-5 py-4">
            <CardTitle className="text-sm font-semibold text-[#f8fafc]">Limits</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 p-5">
            <StepperRow
              label="Max Concurrency"
              unit="workers"
              value={concurrency}
              min={1}
              max={20}
              step={1}
              onChange={(v) => setValue('concurrency', v, { shouldValidate: true })}
            />
            <StepperRow
              label="Max Duration"
              unit={`s (${Math.round(durationSeconds / 60)} min)`}
              value={durationSeconds}
              min={300}
              max={28800}
              step={900}
              onChange={(v) => setValue('durationSeconds', v, { shouldValidate: true })}
            />
            <StepperRow
              label="Rate Limit"
              unit="req/s"
              value={rateLimit}
              min={1}
              max={200}
              step={5}
              onChange={(v) => setValue('rateLimit', v, { shouldValidate: true })}
            />
          </CardContent>
        </Card>
      </div>
      {onSaved && (
        <div className="space-y-2 lg:col-span-12">
          {failed && (
            <p role="alert" className="text-sm text-red-400">
              {failed.message}
              {failed.conflict && (
                <Button type="button" onClick={discardDraft}>
                  Discard draft and load latest
                </Button>
              )}
            </p>
          )}
          <Button
            type="button"
            disabled={
              failed?.conflict ||
              !isValid ||
              saving ||
              (requiresApprovalAck && !state.impactAcknowledged)
            }
            onClick={() => void save()}
          >
            {saving ? 'Saving…' : failed ? 'Retry save' : 'Save settings'}
          </Button>
        </div>
      )}
    </fieldset>
  )
}

interface StepperRowProps {
  label: string
  unit: string
  value: number
  min: number
  max: number
  step: number
  onChange: (next: number) => void
}

function StepperRow({ label, unit, value, min, max, step, onChange }: StepperRowProps) {
  return (
    <div className="flex items-center justify-between rounded-lg border border-[#1e293b] bg-[#090d16] px-3 py-2.5">
      <div>
        <p className="text-xs font-medium text-[#f8fafc]">{label}</p>
        <p className="font-mono text-[11px] text-[#94a3b8]">
          {value} {unit}
        </p>
      </div>
      <div className="flex items-center gap-1.5">
        <Button
          type="button"
          size="icon"
          variant="outline"
          aria-label={`Decrease ${label}`}
          disabled={value <= min}
          onClick={() => onChange(Math.max(min, value - step))}
          className="h-7 w-7 border-[#1e293b] bg-[#0f172a] text-[#f8fafc] hover:bg-[#162033]"
        >
          <Minus className="h-3.5 w-3.5" aria-hidden="true" />
        </Button>
        <Button
          type="button"
          size="icon"
          variant="outline"
          aria-label={`Increase ${label}`}
          disabled={value >= max}
          onClick={() => onChange(Math.min(max, value + step))}
          className="h-7 w-7 border-[#1e293b] bg-[#0f172a] text-[#f8fafc] hover:bg-[#162033]"
        >
          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
        </Button>
      </div>
    </div>
  )
}
