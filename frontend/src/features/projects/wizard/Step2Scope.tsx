import { useEffect, useState } from 'react'
import { zodResolver } from '@hookform/resolvers/zod'
import { AlertTriangle, CheckCircle2, Plus, X, XCircle } from 'lucide-react'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useWizard } from '@/features/projects/wizard/wizard-context'
import { ScopeFormSchema, type ScopeFormValues } from '@/lib/zod-schemas'
import { cn } from '@/lib/utils'
import { isDemo } from '@/mocks/demo-data'
import { projectsService } from '@/services/projects.service'

const PRESET_PORTS = [80, 443, 3000, 8080, 8443]

function isPrivateCidr(cidr: string): boolean {
  return (
    cidr.startsWith('10.') ||
    cidr.startsWith('192.168.') ||
    /^172\.(1[6-9]|2\d|3[0-1])\./.test(cidr)
  )
}

interface Step2ScopeProps {
  onValidityChange: (valid: boolean) => void
  registerSubmitHandler: (handler: () => Promise<boolean>) => void
}

export function Step2Scope({ onValidityChange, registerSubmitHandler }: Step2ScopeProps) {
  const { state, setScope, setScopeValidation } = useWizard()
  const [domainInput, setDomainInput] = useState('')
  const [cidrInput, setCidrInput] = useState('')
  const [portInput, setPortInput] = useState('')
  const [pathInput, setPathInput] = useState('')

  const {
    watch,
    setValue,
    handleSubmit,
    formState: { errors, isValid },
  } = useForm<ScopeFormValues>({
    resolver: zodResolver(ScopeFormSchema),
    mode: 'onChange',
    defaultValues: state.scope,
  })

  const domains = watch('domains')
  const cidrs = watch('cidrs')
  const ports = watch('ports')
  const paths = watch('paths')

  useEffect(() => {
    onValidityChange(isValid)
  }, [isValid, onValidityChange])

  useEffect(() => {
    const subscription = watch((values) => {
      setScope({
        domains: (values.domains ?? []).filter((d): d is string => Boolean(d)),
        cidrs: (values.cidrs ?? []).filter((c): c is string => Boolean(c)),
        ports: (values.ports ?? []).filter((p): p is number => typeof p === 'number'),
        paths: (values.paths ?? []).filter((p): p is string => Boolean(p)),
      })
    })
    return () => subscription.unsubscribe()
  }, [watch, setScope])

  useEffect(() => {
    if (!isDemo) {
      setScopeValidation(null)
      return
    }
    const projectId = state.projectId ?? 'draft'
    let cancelled = false
    const runValidation = async () => {
      try {
        const result = await projectsService.validateScope(projectId, {
          domains,
          cidrs,
          ports,
          paths,
        })
        if (!cancelled) setScopeValidation(result)
      } catch {
        if (!cancelled) setScopeValidation(null)
      }
    }
    void runValidation()
    return () => {
      cancelled = true
    }
  }, [state.projectId, domains, cidrs, ports, paths, setScopeValidation])

  useEffect(() => {
    registerSubmitHandler(async () => {
      let ok = false
      await handleSubmit(async (values) => {
        if (!isDemo) {
          const id = state.projectId
          if (!id) {
            toast.error('Complete project details before saving scope')
            return
          }
          try {
            const { revision } = await projectsService.saveScope(id, values)
            const result = await projectsService.validateScope(id, values)
            setScopeValidation({ ...result, revision })
            if (
              !result.dnsResolves ||
              !result.noOutOfScopeRedirects ||
              !result.privateRangeDeclared ||
              !result.noBlockedDestinations
            ) {
              toast.error('Scope validation failed. Review the domains and ranges.')
              return
            }
          } catch {
            toast.error('Could not save and validate scope. Please retry.')
            return
          }
        }
        setScope(values)
        ok = true
      })()
      return ok
    })
  }, [handleSubmit, registerSubmitHandler, setScope, setScopeValidation, state.projectId])

  const addDomain = () => {
    const val = domainInput.trim()
    if (!val || domains.includes(val)) return
    setValue('domains', [...domains, val], { shouldValidate: true })
    setDomainInput('')
  }

  const addCidr = () => {
    const val = cidrInput.trim()
    if (!val || cidrs.includes(val)) return
    setValue('cidrs', [...cidrs, val], { shouldValidate: true })
    setCidrInput('')
  }

  const togglePort = (port: number) => {
    const next = ports.includes(port) ? ports.filter((p) => p !== port) : [...ports, port]
    setValue('ports', next, { shouldValidate: true })
  }

  const addCustomPortOrRange = () => {
    const raw = portInput.trim()
    if (!raw) return
    if (raw.includes('-')) {
      const [startStr, endStr] = raw.split('-')
      const start = Number(startStr)
      const end = Number(endStr)
      if (
        !Number.isInteger(start) ||
        !Number.isInteger(end) ||
        start < 1 ||
        end > 65535 ||
        start > end
      ) {
        toast.error('Invalid port range')
        return
      }
      if (end - start > 50) {
        toast.error('Port range cannot exceed 50 ports at once')
        return
      }
      const expanded = Array.from({ length: end - start + 1 }, (_, i) => start + i)
      const merged = Array.from(new Set([...ports, ...expanded]))
      setValue('ports', merged, { shouldValidate: true })
      setPortInput('')
      return
    }
    const num = Number(raw)
    if (!Number.isInteger(num) || num < 1 || num > 65535) {
      toast.error('Port must be between 1 and 65535')
      return
    }
    if (!ports.includes(num)) {
      setValue('ports', [...ports, num], { shouldValidate: true })
    }
    setPortInput('')
  }

  const addPath = () => {
    const val = pathInput.trim()
    if (!val || paths.includes(val)) return
    setValue('paths', [...paths, val], { shouldValidate: true })
    setPathInput('')
  }

  const validationRows = [
    { label: 'DNS resolves', ok: state.scopeValidation?.dnsResolves ?? false },
    {
      label: 'No redirects outside scope',
      ok: state.scopeValidation?.noOutOfScopeRedirects ?? false,
    },
    { label: 'Private range declared', ok: state.scopeValidation?.privateRangeDeclared ?? false },
    {
      label: 'No blocked destinations',
      ok: state.scopeValidation?.noBlockedDestinations ?? isDemo,
    },
  ]

  return (
    <div className="grid gap-5 lg:grid-cols-12">
      <Card className="border-[#1e293b] bg-[#0f172a] lg:col-span-8">
        <CardHeader className="border-b border-[#1e293b] px-5 py-4">
          <CardTitle className="text-base font-semibold text-[#f8fafc]">
            Authorized Scope Boundaries
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-5 p-5">
          <div className="space-y-2">
            <Label htmlFor="scope-domain-input" className="text-xs font-medium text-[#f8fafc]">
              Authorized Domains
            </Label>
            <div className="flex gap-2">
              <Input
                id="scope-domain-input"
                value={domainInput}
                onChange={(e) => setDomainInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault()
                    addDomain()
                  }
                }}
                placeholder="api.example.internal or *.example.internal"
                className="border-[#1e293b] bg-[#090d16] font-mono text-xs text-[#f8fafc] focus-visible:ring-[#22d3ee]"
              />
              <Button
                type="button"
                variant="outline"
                onClick={addDomain}
                className="border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033]"
              >
                <Plus className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                Add domain
              </Button>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {domains.map((domain) => (
                <Badge
                  key={domain}
                  variant="outline"
                  className="gap-1.5 border-[#22d3ee]/40 bg-[#22d3ee]/10 font-mono text-xs text-[#22d3ee]"
                >
                  {domain}
                  <button
                    type="button"
                    aria-label={`Remove ${domain}`}
                    onClick={() =>
                      setValue(
                        'domains',
                        domains.filter((d) => d !== domain),
                        { shouldValidate: true },
                      )
                    }
                  >
                    <X className="h-3 w-3" aria-hidden="true" />
                  </button>
                </Badge>
              ))}
            </div>
            {errors.domains ? (
              <p role="alert" className="text-xs text-[#ef4444]">
                {errors.domains.message}
              </p>
            ) : null}
          </div>

          <div className="space-y-2">
            <Label htmlFor="scope-cidr-input" className="text-xs font-medium text-[#f8fafc]">
              CIDR Ranges
            </Label>
            <div className="flex gap-2">
              <Input
                id="scope-cidr-input"
                value={cidrInput}
                onChange={(e) => setCidrInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault()
                    addCidr()
                  }
                }}
                placeholder="10.24.10.0/24"
                className="border-[#1e293b] bg-[#090d16] font-mono text-xs text-[#f8fafc] focus-visible:ring-[#22d3ee]"
              />
              <Button
                type="button"
                variant="outline"
                onClick={addCidr}
                className="border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033]"
              >
                <Plus className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                Add CIDR
              </Button>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {cidrs.map((cidr) => {
                const privateRange = isPrivateCidr(cidr)
                return (
                  <Badge
                    key={cidr}
                    variant="outline"
                    className={cn(
                      'gap-1.5 font-mono text-xs',
                      privateRange
                        ? 'border-[#fbbf24]/50 bg-[#fbbf24]/10 text-[#fbbf24]'
                        : 'border-[#334155] bg-[#090d16] text-[#f8fafc]',
                    )}
                  >
                    {privateRange ? (
                      <AlertTriangle
                        className="h-3 w-3 text-[#fbbf24]"
                        aria-label="Private RFC1918 range"
                      />
                    ) : null}
                    {cidr}
                    <button
                      type="button"
                      aria-label={`Remove ${cidr}`}
                      onClick={() =>
                        setValue(
                          'cidrs',
                          cidrs.filter((c) => c !== cidr),
                          { shouldValidate: true },
                        )
                      }
                    >
                      <X className="h-3 w-3" aria-hidden="true" />
                    </button>
                  </Badge>
                )
              })}
            </div>
            {errors.cidrs ? (
              <p role="alert" className="text-xs text-[#ef4444]">
                {errors.cidrs.message}
              </p>
            ) : null}
          </div>

          <div className="space-y-2">
            <Label className="text-xs font-medium text-[#f8fafc]">Authorized Ports</Label>
            <div className="flex flex-wrap items-center gap-2">
              {PRESET_PORTS.map((port) => {
                const selected = ports.includes(port)
                return (
                  <button
                    key={port}
                    type="button"
                    onClick={() => togglePort(port)}
                    className={cn(
                      'rounded-full border px-3 py-1 font-mono text-xs font-medium transition-colors',
                      selected
                        ? 'border-[#22d3ee] bg-[#22d3ee]/15 text-[#22d3ee]'
                        : 'border-[#1e293b] bg-[#090d16] text-[#94a3b8] hover:text-[#f8fafc]',
                    )}
                  >
                    {port}
                  </button>
                )
              })}
            </div>
            <div className="flex gap-2 pt-1">
              <Input
                value={portInput}
                onChange={(e) => setPortInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault()
                    addCustomPortOrRange()
                  }
                }}
                placeholder="Custom port or range (e.g. 9000 or 8000-8005)"
                aria-label="Custom port or range"
                className="border-[#1e293b] bg-[#090d16] font-mono text-xs text-[#f8fafc] focus-visible:ring-[#22d3ee]"
              />
              <Button
                type="button"
                variant="outline"
                onClick={addCustomPortOrRange}
                className="border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033]"
              >
                Add port
              </Button>
            </div>
            {errors.ports ? (
              <p role="alert" className="text-xs text-[#ef4444]">
                {errors.ports.message}
              </p>
            ) : null}
          </div>

          <div className="space-y-2">
            <Label htmlFor="scope-path-input" className="text-xs font-medium text-[#f8fafc]">
              Target Paths <span className="text-[#94a3b8]">(optional)</span>
            </Label>
            <div className="flex gap-2">
              <Input
                id="scope-path-input"
                value={pathInput}
                onChange={(e) => setPathInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault()
                    addPath()
                  }
                }}
                placeholder="/api/v1"
                className="border-[#1e293b] bg-[#090d16] font-mono text-xs text-[#f8fafc] focus-visible:ring-[#22d3ee]"
              />
              <Button
                type="button"
                variant="outline"
                onClick={addPath}
                className="border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033]"
              >
                <Plus className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                Add path
              </Button>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {paths.map((path) => (
                <Badge
                  key={path}
                  variant="outline"
                  className="gap-1.5 border-[#334155] bg-[#090d16] font-mono text-xs text-[#f8fafc]"
                >
                  {path}
                  <button
                    type="button"
                    aria-label={`Remove ${path}`}
                    onClick={() =>
                      setValue(
                        'paths',
                        paths.filter((p) => p !== path),
                        { shouldValidate: true },
                      )
                    }
                  >
                    <X className="h-3 w-3" aria-hidden="true" />
                  </button>
                </Badge>
              ))}
            </div>
            {errors.paths ? (
              <p role="alert" className="text-xs text-[#ef4444]">
                {errors.paths.message}
              </p>
            ) : null}
          </div>
        </CardContent>
      </Card>

      <div className="lg:col-span-4">
        <Card className="border-[#1e293b] bg-[#0f172a]">
          <CardHeader className="flex flex-row items-center justify-between border-b border-[#1e293b] px-5 py-4">
            <CardTitle className="text-sm font-semibold text-[#f8fafc]">Scope Validation</CardTitle>
            {isDemo ? (
              <Badge className="border border-[#ef4444]/40 bg-[#ef4444]/15 px-1.5 py-0 text-[10px] font-semibold uppercase tracking-wider text-[#ef4444]">
                DEMO
              </Badge>
            ) : null}
          </CardHeader>
          <CardContent className="space-y-3 p-5">
            {!isDemo && !state.scopeValidation && (
              <p className="text-xs text-[#94a3b8]">Continue to save and validate this scope.</p>
            )}
            {validationRows.map((row) => (
              <div
                key={row.label}
                className="flex items-center justify-between rounded-lg border border-[#1e293b] bg-[#090d16] px-3 py-2.5 text-xs"
              >
                <span className="text-[#f8fafc]">{row.label}</span>
                {row.ok ? (
                  <span className="inline-flex items-center gap-1.5 text-right font-medium text-[#34d399]">
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    <span>✓</span>
                    <span className="text-[11px] font-normal text-[#94a3b8]">
                      {isDemo
                        ? 'Client-side check · server validation is authoritative'
                        : 'Server check passed'}
                    </span>
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 font-medium text-[#94a3b8]">
                    <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                    Pending
                  </span>
                )}
              </div>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
