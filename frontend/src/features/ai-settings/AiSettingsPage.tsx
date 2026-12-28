import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  CheckCircle2,
  Cpu,
  KeyRound,
  Loader2,
  Lock,
  Network,
  Server,
  ShieldCheck,
  Sparkles,
  XCircle,
  Zap,
  type LucideIcon,
} from 'lucide-react'
import { toast } from 'sonner'

import { ErrorPanel } from '@/components/shared/ErrorPanel'

import { LoadingSkeleton } from '@/components/shared/LoadingSkeleton'
import { PageHeader } from '@/components/shared/PageHeader'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { Switch } from '@/components/ui/switch'
import { formatDate } from '@/lib/formatters'
import { useAuth } from '@/features/auth'
import { queryKeys } from '@/lib/query-keys'
import { cn } from '@/lib/utils'
import { isDemo } from '@/mocks/demo-data'
import { aiService, type AiConnectionTestResult } from '@/services/ai.service'
import type { AiProviderConfig, AiProviderName } from '@/types/domain'

const PROVIDERS: Array<{
  id: AiProviderName
  name: string
  note: string
  icon: LucideIcon
}> = [
  {
    id: 'gemini',
    name: 'Gemini',
    note: 'Google Gemini models with structured security triage output',
    icon: Sparkles,
  },
  {
    id: 'groq',
    name: 'Groq',
    note: 'Groq cloud inference for remediation summaries',
    icon: Zap,
  },
  {
    id: 'openrouter',
    name: 'OpenRouter',
    note: 'Cloud model routing through OpenRouter',
    icon: Network,
  },
  {
    id: 'ollama',
    name: 'Local Ollama',
    note: 'Locally configured Ollama service',
    icon: Server,
  },
]

const REDACTION_ITEMS = {
  stripAuthHeaders: 'Authorization headers',
  maskCookies: 'Cookies',
  redactTokensAndKeys: 'Tokens and keys',
  maskInternalIps: 'Internal IPs',
} as const

export function AiSettingsPage() {
  const queryClient = useQueryClient()

  const { currentUser } = useAuth()
  const queryKey = queryKeys.ai.config(currentUser?.id ?? '')
  const configQuery = useQuery({
    queryKey,
    enabled: currentUser?.role === 'head',
    queryFn: () => aiService.getConfig(),
  })

  const [selectedProvider, setSelectedProvider] = useState<AiProviderName | null>(null)
  const [apiKey, setApiKey] = useState('')
  const [isRotatingKey, setIsRotatingKey] = useState(false)
  const [ollamaBaseUrl, setOllamaBaseUrl] = useState<string | null>(null)
  const [enabledOverride, setEnabledOverride] = useState<boolean | null>(null)
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [testResult, setTestResult] = useState<AiConnectionTestResult | null>(null)
  const [testErrorCode, setTestErrorCode] = useState<string | null>(null)
  const [redactionInfoOpen, setRedactionInfoOpen] = useState(false)

  if (configQuery.isLoading) {
    return (
      <div className="space-y-6">
        <LoadingSkeleton variant="card" count={2} />
        <LoadingSkeleton variant="table-row" count={4} columns={2} />
      </div>
    )
  }

  if (configQuery.error || !configQuery.data) {
    return (
      <ErrorPanel
        title="AI settings unavailable"
        code="AI_CONFIG_FETCH_FAILED"
        error={configQuery.error}
        onRetry={() => void configQuery.refetch()}
      />
    )
  }

  const config: AiProviderConfig = configQuery.data
  const activeProvider = selectedProvider ?? config.provider
  const isEnabled = enabledOverride ?? config.enabled ?? false
  const hasStoredKey = activeProvider === config.provider && Boolean(config.maskedKey)
  const showKeyInput = activeProvider !== 'ollama' && (!hasStoredKey || isRotatingKey)

  const handleTestConnection = async () => {
    const consent =
      !isDemo &&
      window.confirm(
        `Send “Reply with OK.” to ${config.provider} for a connection check? This may use quota.`,
      )
    if (!isDemo && !consent) return
    setTesting(true)
    setTestResult(null)
    setTestErrorCode(null)
    try {
      const result = await aiService.testConnection(config, consent)
      setTestResult(result)
      if (result.ok) {
        toast.success(`Connection verified (${result.latencyMs}ms)`)
      } else {
        setTestErrorCode(result.message.replaceAll('_', ' '))
        toast.error('Connection test failed')
      }
    } catch {
      setTestErrorCode('Connection unavailable. Check the local API and retry.')
      toast.error('Connection test failed')
    } finally {
      setTesting(false)
    }
  }

  const stop = async (action: 'disable' | 'revoke' | 'delete') => {
    if (
      action !== 'disable' &&
      !window.confirm(
        action === 'delete'
          ? 'Delete your local configuration?'
          : 'Remove the stored credential locally? Provider-side revocation is separate.',
      )
    )
      return
    setTestResult(null)
    setTestErrorCode(null)
    setSaving(true)
    setApiKey('')
    try {
      if (action === 'delete') await aiService.deleteConfig()
      const updated =
        action === 'delete' ? await aiService.getConfig() : await aiService.stopConfig(action)
      queryClient.setQueriesData({ queryKey, exact: true }, updated)
      setSelectedProvider(null)
      setEnabledOverride(null)
      setIsRotatingKey(false)
      setOllamaBaseUrl(null)
    } catch {
      toast.error('Settings update failed. Refresh and retry.')
    } finally {
      setSaving(false)
    }
  }
  const handleSave = async () => {
    setTestResult(null)
    setTestErrorCode(null)
    setSaving(true)
    try {
      const submittedKey = activeProvider !== 'ollama' && apiKey.trim() ? apiKey.trim() : undefined
      const updated = await aiService.saveConfig({
        provider: activeProvider,
        apiKey: submittedKey,
        baseUrl:
          activeProvider === 'ollama' ? (ollamaBaseUrl ?? config.baseUrl ?? '').trim() : undefined,
        redactionPolicy: config.redactionPolicy,
        enabled: isEnabled,
      })

      // Write-once: immediately clear key from memory and unmount input
      setApiKey('')
      setIsRotatingKey(false)
      queryClient.setQueriesData({ queryKey, exact: true }, updated)
      toast.success('AI provider configuration saved')
    } catch {
      toast.error('Failed to save AI provider configuration')
    } finally {
      setApiKey('')
      setSaving(false)
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="AI Provider"
        subtitle="Analysis and reporting layer — never the scanning engine"
      />

      <div className="grid gap-5 lg:grid-cols-12">
        <Card className="max-w-2xl border-[#1e293b] bg-[#0f172a] lg:col-span-8">
          <CardHeader className="border-b border-[#1e293b] px-5 py-4">
            <CardTitle className="flex items-center gap-2 text-base font-semibold text-[#f8fafc]">
              <Cpu className="h-4 w-4 text-[#a78bfa]" aria-hidden="true" />
              Provider Configuration
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-6 p-5">
            <div className="space-y-2.5">
              <Label className="text-xs font-medium text-[#f8fafc]">Provider Selection</Label>
              <RadioGroup
                value={activeProvider}
                onValueChange={(val) => {
                  setSelectedProvider(val as AiProviderName)
                  setApiKey('')
                  setIsRotatingKey(false)
                  setTestResult(null)
                  setTestErrorCode(null)
                }}
                className="grid gap-3 sm:grid-cols-2"
              >
                {PROVIDERS.map((provider) => {
                  const Icon = provider.icon
                  const selected = activeProvider === provider.id
                  return (
                    <label
                      key={provider.id}
                      className={cn(
                        'flex cursor-pointer items-start gap-3 rounded-xl border p-3.5 transition-colors',
                        selected
                          ? 'border-[#22d3ee] bg-[#22d3ee]/10'
                          : 'border-[#1e293b] bg-[#090d16] hover:border-[#334155]',
                      )}
                    >
                      <RadioGroupItem value={provider.id} className="mt-0.5" />
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <Icon className="h-3.5 w-3.5 text-[#a78bfa]" aria-hidden="true" />
                          <span className="text-sm font-medium text-[#f8fafc]">
                            {provider.name}
                          </span>
                        </div>
                        <p className="mt-1 text-xs leading-snug text-[#94a3b8]">{provider.note}</p>
                      </div>
                    </label>
                  )
                })}
              </RadioGroup>
            </div>

            {activeProvider === 'ollama' ? (
              <div className="space-y-1.5">
                <Label htmlFor="ollama-base-url" className="text-xs font-medium text-[#f8fafc]">
                  Base URL
                </Label>
                <Input
                  id="ollama-base-url"
                  type="url"
                  value={ollamaBaseUrl ?? config.baseUrl ?? ''}
                  onChange={(e) => setOllamaBaseUrl(e.target.value)}
                  placeholder="http://localhost:11434"
                  className="border-[#1e293b] bg-[#090d16] font-mono text-xs text-[#f8fafc] focus-visible:ring-[#22d3ee]"
                />
              </div>
            ) : (
              <div className="space-y-2">
                <Label htmlFor="ai-api-key" className="text-xs font-medium text-[#f8fafc]">
                  API Key
                </Label>

                {showKeyInput ? (
                  <div className="flex gap-2">
                    <div className="relative flex-1">
                      <Input
                        id="ai-api-key"
                        autoComplete="off"
                        spellCheck={false}
                        type="password"
                        value={apiKey}
                        onChange={(e) => setApiKey(e.target.value)}
                        placeholder="Enter API key"
                        className="border-[#1e293b] bg-[#090d16] pr-10 font-mono text-xs text-[#f8fafc] focus-visible:ring-[#22d3ee]"
                      />
                    </div>
                    {hasStoredKey ? (
                      <Button
                        type="button"
                        variant="outline"
                        onClick={() => {
                          setApiKey('')
                          setIsRotatingKey(false)
                        }}
                        className="border-[#1e293b] bg-[#090d16] text-xs text-[#94a3b8]"
                      >
                        Cancel
                      </Button>
                    ) : null}
                  </div>
                ) : (
                  <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#1e293b] bg-[#090d16] px-3.5 py-2.5">
                    <div className="flex items-center gap-2.5">
                      <KeyRound className="h-4 w-4 text-[#22d3ee]" aria-hidden="true" />
                      <div>
                        <p className="font-mono text-xs font-medium text-[#f8fafc]">
                          {config.maskedKey}
                        </p>
                        <p className="text-[11px] text-[#94a3b8]">
                          Last updated {config.updatedAt ? formatDate(config.updatedAt) : 'Never'}
                        </p>
                      </div>
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => setIsRotatingKey(true)}
                      className="h-7 border-[#1e293b] bg-[#0f172a] text-xs text-[#f8fafc] hover:bg-[#162033]"
                    >
                      Rotate key
                    </Button>
                  </div>
                )}
              </div>
            )}

            <div className="flex flex-wrap items-center gap-3">
              <Button
                type="button"
                variant="ghost"
                disabled={
                  testing ||
                  saving ||
                  (!isDemo &&
                    (!config.modelConfigured ||
                      config.state !== 'enabled' ||
                      activeProvider !== config.provider ||
                      !isEnabled ||
                      isRotatingKey ||
                      !!apiKey))
                }
                onClick={() => void handleTestConnection()}
                className="border border-[#1e293b] bg-[#090d16] text-xs text-[#f8fafc] hover:bg-[#162033]"
              >
                {testing ? (
                  <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                ) : (
                  <ShieldCheck className="mr-1.5 h-3.5 w-3.5 text-[#22d3ee]" aria-hidden="true" />
                )}
                Test connection
              </Button>

              {!isDemo && (
                <>
                  <span role="status">Configuration {config.state}</span>
                  {config.state === 'enabled' && !config.modelConfigured && (
                    <p>No supported model configured on this installation.</p>
                  )}
                  {config.state === 'locked' && (
                    <p>Restore the installation key or replace the credential.</p>
                  )}
                  {config.state !== 'empty' && (
                    <>
                      <Button
                        disabled={saving}
                        variant="outline"
                        onClick={() => void stop('disable')}
                      >
                        Disable
                      </Button>
                      {config.maskedKey && (
                        <Button
                          disabled={saving}
                          variant="outline"
                          onClick={() => void stop('revoke')}
                        >
                          Revoke locally
                        </Button>
                      )}
                      <Button
                        disabled={saving}
                        variant="destructive"
                        onClick={() => void stop('delete')}
                      >
                        Delete configuration
                      </Button>
                    </>
                  )}
                </>
              )}
              {testResult?.ok ? (
                <span className="inline-flex items-center gap-1.5 text-xs text-[#34d399]">
                  <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                  Connected ({testResult.latencyMs}ms)
                </span>
              ) : null}

              {testErrorCode ? (
                <span className="inline-flex items-center gap-1.5 font-mono text-xs text-[#ef4444]">
                  <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                  {testErrorCode}
                </span>
              ) : null}
            </div>

            <div className="space-y-2.5 rounded-xl border border-[#1e293b] bg-[#090d16] p-4">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-[#94a3b8]">
                  Redaction Policy
                </h3>
                <button
                  type="button"
                  onClick={() => setRedactionInfoOpen(true)}
                  className="text-xs font-medium text-[#22d3ee] hover:text-[#22d3ee]/80"
                >
                  View policy
                </button>
              </div>
              <div className="grid gap-2 sm:grid-cols-2">
                {Object.entries(REDACTION_ITEMS).map(([key, item]) => (
                  <div key={item} className="flex items-center gap-2 text-xs text-[#f8fafc]">
                    {config.redactionPolicy?.[key as keyof typeof REDACTION_ITEMS] ? (
                      <CheckCircle2 className="h-3.5 w-3.5 text-[#34d399]" aria-label="Enabled" />
                    ) : (
                      <span>—</span>
                    )}
                    <span>{item}</span>
                  </div>
                ))}
              </div>
            </div>

            <div className="flex items-center justify-between rounded-xl border border-[#1e293b] bg-[#090d16] p-4">
              <div>
                <Label htmlFor="ai-enabled-toggle" className="text-sm font-medium text-[#f8fafc]">
                  Enable configuration
                </Label>
                <p className="mt-0.5 text-xs text-[#94a3b8]">
                  Testing sends a fixed message to the saved provider and may use quota. No evidence
                  is sent.
                </p>
              </div>
              <Switch
                id="ai-enabled-toggle"
                checked={isEnabled}
                onCheckedChange={(value) => {
                  setEnabledOverride(value)
                  setTestResult(null)
                  setTestErrorCode(null)
                }}
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#1e293b] pt-4">
              <span className="font-mono text-xs text-[#94a3b8]">
                Last updated: {config.updatedAt ? formatDate(config.updatedAt) : 'Never'}
              </span>
              <Button
                type="button"
                disabled={saving || (showKeyInput && !apiKey.trim())}
                onClick={() => void handleSave()}
                className="bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
              >
                {saving ? 'Saving...' : 'Save Configuration'}
              </Button>
            </div>
          </CardContent>
        </Card>

        <div className="lg:col-span-4">
          <Card className="border-[#1e293b] bg-[#0f172a]">
            <CardHeader className="border-b border-[#1e293b] px-5 py-4">
              <CardTitle className="text-sm font-semibold text-[#f8fafc]">
                Privacy boundary
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4 p-5">
              <div className="flex h-24 items-center justify-center rounded-xl border border-[#1e293b] bg-[#090d16]">
                <div className="flex h-12 w-12 items-center justify-center rounded-full border border-[#a78bfa]/40 bg-[#a78bfa]/10 text-[#a78bfa]">
                  <Lock className="h-5 w-5" aria-hidden="true" />
                </div>
              </div>
              <p className="text-xs leading-relaxed text-[#94a3b8]">
                Only redacted summaries may be shared with AI providers. Never send raw evidence or
                credentials.
              </p>
            </CardContent>
          </Card>
        </div>
      </div>

      <Dialog open={redactionInfoOpen} onOpenChange={setRedactionInfoOpen}>
        <DialogContent className="border-[#1e293b] bg-[#0f172a] text-[#f8fafc]">
          <DialogHeader>
            <DialogTitle>Redaction Policy (Read-Only)</DialogTitle>
            <DialogDescription className="text-[#94a3b8]">
              The displayed settings reflect the provider configuration. Policy editing is
              unavailable here.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              type="button"
              onClick={() => setRedactionInfoOpen(false)}
              className="bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
            >
              Close
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
