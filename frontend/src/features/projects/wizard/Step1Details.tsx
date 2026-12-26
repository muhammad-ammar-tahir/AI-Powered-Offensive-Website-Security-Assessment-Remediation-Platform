import { useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { queryKeys } from '@/lib/query-keys'
import { useEffect, useState } from 'react'
import { zodResolver } from '@hookform/resolvers/zod'
import { AlertTriangle, CheckCircle2, Globe, Loader2, XCircle } from 'lucide-react'
import { Controller, useForm } from 'react-hook-form'
import { toast } from 'sonner'

import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { useWizard } from '@/features/projects/wizard/wizard-context'
import { ProjectFormSchema, type ProjectFormValues } from '@/lib/zod-schemas'
import { projectsService } from '@/services/projects.service'

const localRelease = import.meta.env.VITE_RELEASE === 'true'

interface Step1DetailsProps {
  onValidityChange: (valid: boolean) => void
  registerSubmitHandler: (handler: () => Promise<boolean>) => void
}

export function Step1Details({ onValidityChange, registerSubmitHandler }: Step1DetailsProps) {
  const { state, clearDraft, setDetails, setProjectId, setDnsValidation } = useWizard()
  const client = useQueryClient()
  const navigate = useNavigate()
  const [validatingDns, setValidatingDns] = useState(false)
  const [dnsError, setDnsError] = useState<string | null>(null)

  const {
    register,
    control,
    watch,
    getValues,
    handleSubmit,
    formState: { errors, isValid },
  } = useForm<ProjectFormValues>({
    resolver: zodResolver(ProjectFormSchema),
    mode: 'onChange',
    defaultValues: state.details,
  })

  useEffect(() => {
    onValidityChange(isValid)
  }, [isValid, onValidityChange])

  useEffect(() => {
    const subscription = watch((values) => {
      setDetails({
        name: values.name ?? '',
        url: values.url ?? '',
        owner: values.owner ?? state.details.owner,
        environment: values.environment ?? 'staging',
        description: values.description ?? '',
      })
    })
    return () => subscription.unsubscribe()
  }, [watch, setDetails, state.details.owner])

  useEffect(() => {
    registerSubmitHandler(async () => {
      let accepted = false
      await handleSubmit(async (values) => {
        try {
          if (!localRelease && state.projectId) {
            await projectsService.update(state.projectId, values)
          } else {
            const created = await projectsService.create(values)
            if (localRelease) {
              clearDraft()
              void client.invalidateQueries({ queryKey: queryKeys.projects.list() })
              navigate('/findings?projectId=' + encodeURIComponent(created.id), { replace: true })
              return
            }
            setProjectId(created.id)
          }
          setDetails(values)
          accepted = true
        } catch {
          toast.error('Failed to register project draft')
          accepted = false
        }
      })()
      return accepted
    })
  }, [
    handleSubmit,
    registerSubmitHandler,
    setDetails,
    setProjectId,
    state.projectId,
    clearDraft,
    client,
    navigate,
  ])

  const handleValidateDns = async () => {
    const url = getValues('url')
    if (!url) return
    setValidatingDns(true)
    setDnsError(null)
    try {
      const result = await projectsService.validateDns(url)
      setDnsValidation(result)
      if (result.reachable) {
        toast.success(`DNS resolved for ${result.hostname}`)
      } else {
        toast.error(`DNS lookup failed for ${result.hostname}`)
      }
    } catch {
      setDnsValidation(null)
      setDnsError('DNS validation failed. Verify the URL and try again.')
      toast.error('DNS validation failed')
    } finally {
      setValidatingDns(false)
    }
  }

  return (
    <div className="grid gap-5 lg:grid-cols-12">
      <Card className="border-[#1e293b] bg-[#0f172a] lg:col-span-8">
        <CardHeader className="border-b border-[#1e293b] px-5 py-4">
          <CardTitle className="text-base font-semibold text-[#f8fafc]">Project Details</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4 p-5">
          <div className="space-y-1.5">
            <Label htmlFor="project-name" className="text-xs font-medium text-[#f8fafc]">
              Project Name
            </Label>
            <Input
              id="project-name"
              placeholder="e.g. Core Auth Gateway"
              className="border-[#1e293b] bg-[#090d16] text-sm text-[#f8fafc] focus-visible:ring-[#22d3ee]"
              {...register('name')}
            />
            {errors.name ? (
              <p role="alert" className="text-xs text-[#ef4444]">
                {errors.name.message}
              </p>
            ) : null}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="project-url" className="text-xs font-medium text-[#f8fafc]">
              Target URL
            </Label>
            <div className="flex flex-col gap-2 sm:flex-row">
              <Input
                id="project-url"
                type="url"
                placeholder="https://app.example.internal"
                className="flex-1 border-[#1e293b] bg-[#090d16] font-mono text-sm text-[#f8fafc] focus-visible:ring-[#22d3ee]"
                {...register('url')}
              />
              {!localRelease && (
                <Button
                  type="button"
                  variant="ghost"
                  onClick={() => void handleValidateDns()}
                  disabled={validatingDns || Boolean(errors.url) || !watch('url')}
                  className="border border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033]"
                >
                  {validatingDns ? (
                    <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                  ) : (
                    <Globe className="mr-1.5 h-3.5 w-3.5 text-[#22d3ee]" aria-hidden="true" />
                  )}
                  Validate DNS
                </Button>
              )}
            </div>
            {errors.url ? (
              <p role="alert" className="text-xs text-[#ef4444]">
                {errors.url.message}
              </p>
            ) : null}
            {!localRelease && state.dnsValidation ? (
              <div className="flex items-center gap-1.5 text-xs">
                {state.dnsValidation.reachable ? (
                  <>
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#34d399]" aria-hidden="true" />
                    <span className="text-[#34d399]">
                      ✓ DNS resolved ({state.dnsValidation.resolvedIps.join(', ')})
                    </span>
                  </>
                ) : (
                  <>
                    <XCircle className="h-3.5 w-3.5 text-[#ef4444]" aria-hidden="true" />
                    <span className="text-[#ef4444]">✗ DNS did not resolve</span>
                  </>
                )}
              </div>
            ) : null}
            {dnsError ? (
              <div className="flex items-center gap-1.5 text-xs text-[#ef4444]">
                <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                <span>✗ {dnsError}</span>
              </div>
            ) : null}
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="project-owner" className="text-xs font-medium text-[#f8fafc]">
                Owner
              </Label>
              <Input
                id="project-owner"
                readOnly
                {...register('owner')}
                className="bg-background text-sm text-muted-foreground"
              />
              {errors.owner ? (
                <p role="alert" className="text-xs text-[#ef4444]">
                  {errors.owner.message}
                </p>
              ) : null}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="project-env" className="text-xs font-medium text-[#f8fafc]">
                Environment
              </Label>
              <Controller
                name="environment"
                control={control}
                render={({ field }) => (
                  <Select value={field.value} onValueChange={field.onChange}>
                    <SelectTrigger
                      id="project-env"
                      className="border-[#1e293b] bg-[#090d16] text-sm text-[#f8fafc]"
                    >
                      <SelectValue placeholder="Select environment" />
                    </SelectTrigger>
                    <SelectContent className="border-[#1e293b] bg-[#0f172a] text-[#f8fafc]">
                      <SelectItem value="production">Production</SelectItem>
                      <SelectItem value="staging">Staging</SelectItem>
                      <SelectItem value="development">Development</SelectItem>
                    </SelectContent>
                  </Select>
                )}
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="project-description" className="text-xs font-medium text-[#f8fafc]">
              Description <span className="text-[#94a3b8]">(optional)</span>
            </Label>
            <Textarea
              id="project-description"
              rows={3}
              placeholder="Service boundaries, auth flows, or critical endpoints..."
              className="border-[#1e293b] bg-[#090d16] text-sm text-[#f8fafc] focus-visible:ring-[#22d3ee]"
              {...register('description')}
            />
          </div>
        </CardContent>
      </Card>

      <div className="lg:col-span-4">
        <Card className="border-[#fbbf24]/40 bg-[#fbbf24]/10">
          <CardHeader className="px-5 pb-2 pt-5">
            <CardTitle className="flex items-center gap-2 text-sm font-semibold text-[#fbbf24]">
              <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
              {localRelease ? 'Local evidence only' : 'Scope policy notice'}
            </CardTitle>
          </CardHeader>
          <CardContent className="px-5 pb-5 text-xs leading-relaxed text-[#fde68a]">
            {localRelease
              ? 'The URL identifies your project. Registration does not contact it. Import a saved report after creating the project.'
              : 'Only explicitly authorized assets may be assessed. Approval is required before any assessment.'}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
