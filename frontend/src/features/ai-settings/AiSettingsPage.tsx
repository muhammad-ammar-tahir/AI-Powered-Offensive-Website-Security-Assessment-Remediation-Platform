import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  Lock,
  Network,
  RotateCcw,
  Server,
  ShieldCheck,
  Sparkles,
  XCircle,
  Zap,
  type LucideIcon,
} from 'lucide-react'
import { toast } from 'sonner'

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
import { queryKeys } from '@/lib/query-keys'
import { cn } from '@/lib/utils'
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
    note: 'Ultra-low latency inference for remediation summaries',
    icon: Zap,
  },
  {
    id: 'openrouter',
    name: 'OpenRouter',
    note: 'Unified routing across approved enterprise LLM endpoints',
    icon: Network,
  },
  {
    id: 'ollama',
    name: 'Local Ollama',
    note: 'Self-hosted on-prem inference with zero external egress',
    icon: Server,
  },
]

const REDACTION_ITEMS = ['Tokens', 'Cookies', 'Passwords', 'API keys', 'Personal data'] as const

export function AiSettingsPage() {
  const queryClient = useQueryClient()

  const configQuery = useQuery({
    queryKey: queryKeys.ai.config,
    queryFn: () => aiService.getConfig(),
  })

  const [selectedProvider, setSelectedProvider] = useState<AiProviderName | null>(null)
  const [apiKey, setApiKey] = useState('')
  const [showKey, setShowKey] = useState(false)
  const [isRotatingKey, setIsRotatingKey] = useState(false)
  const [ollamaBaseUrl, setOllamaBaseUrl] = useState('http://localhost:11434')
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
      <div
        role="alert"
        className="flex flex-col items-center justify-center rounded-xl border border-[#ef4444]/40 bg-[#0f172a] px-6 py-10 text-center"
      >
        <AlertTriangle className="h-6 w-6 text-[#ef4444]" aria-hidden="true" />
        <h2 className="mt-3 text-base font-semibold text-[#f8fafc]">
          Failed to load AI provider settings
        </h2>
        <p className="mt-1 font-mono text-xs text-[#94a3b8]">AI_CONFIG_FETCH_FAILED</p>
        <Button
          type="button"
          onClick={() => void configQuery.refetch()}
          className="mt-4 bg-[#22d3ee] font-semibold text-[#090d16] hover:bg-[#22d3ee]/90"
        >
          <RotateCcw className="mr-1.5 h-4 w-4" aria-hidden="true" />
          Retry
        </Button>
      </div>
    )
  }

  const config: AiProviderConfig = configQuery.data
  const activeProvider = selectedProvider ?? config.provider
  const isEnabled = enabledOverride ?? config.enabled ?? true
  const hasStoredKey = Boolean(config.maskedKey)
  const showKeyInput = activeProvider !== 'ollama' && (!hasStoredKey || isRotatingKey)

  const handleTestConnection = async () => {
    setTesting(true)
    setTestResult(null)
    setTestErrorCode(null)
    try {
      const result = await aiService.testConnection()
      setTestResult(result)
      if (result.ok) {
        toast.success(`Connection verified (${result.latencyMs}ms)`)
      } else {
        setTestErrorCode('PROVIDER_UNREACHABLE')
        toast.error('Connection test failed')
      }
    } catch {
      setTestErrorCode('CONNECTION_TEST_ERROR')
      toast.error('Connection test failed')
    } finally {
      setTesting(false)
    }
  }

  const handleSave = async () => {
    setSaving(true)
    try {
      const submittedKey = activeProvider !== 'ollama' && apiKey.trim() ? apiKey.trim() : undefined
      const updated = await aiService.saveConfig({
        provider: activeProvider,
        apiKey: submittedKey,
        baseUrl: activeProvider === 'ollama' ? ollamaBaseUrl.trim() : undefined,
        redactionPolicy: config.redactionPolicy,
        enabled: isEnabled,
      })

      // Write-once: immediately clear key from memory and unmount input
      setApiKey('')
      setShowKey(false)
      setIsRotatingKey(false)
      queryClient.setQueryData(queryKeys.ai.config, updated)
      toast.success('AI provider configuration saved')
    } catch {
      toast.error('Failed to save AI provider configuration')
    } finally {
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
                  value={ollamaBaseUrl}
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
                        type={showKey ? 'text' : 'password'}
                        value={apiKey}
                        onChange={(e) => setApiKey(e.target.value)}
                        autoComplete="off"
                        placeholder="Enter API key (will be stored encrypted server-side)"
                        className="border-[#1e293b] bg-[#090d16] pr-10 font-mono text-xs text-[#f8fafc] focus-visible:ring-[#22d3ee]"
                      />
                      <button
                        type="button"
                        onClick={() => setShowKey((prev) => !prev)}
                        aria-label={showKey ? 'Hide API key' : 'Show API key'}
                        className="absolute inset-y-0 right-0 flex w-9 items-center justify-center text-[#94a3b8] hover:text-[#f8fafc]"
                      >
                        {showKey ? (
                          <EyeOff className="h-4 w-4" aria-hidden="true" />
                        ) : (
                          <Eye className="h-4 w-4" aria-hidden="true" />
                        )}
                      </button>
                    </div>
                    {hasStoredKey ? (
                      <Button
                        type="button"
                        variant="outline"
                        onClick={() => {
                          setApiKey('')
                          setShowKey(false)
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
                          {config.maskedKey || 'sk-••••••••'}
                        </p>
                        <p className="text-[11px] text-[#94a3b8]">
                          Last updated {formatDate(config.updatedAt)}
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
                disabled={testing}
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
                  Edit
                </button>
              </div>
              <div className="grid gap-2 sm:grid-cols-2">
                {REDACTION_ITEMS.map((item) => (
                  <div key={item} className="flex items-center gap-2 text-xs text-[#f8fafc]">
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#34d399]" aria-hidden="true" />
                    <span>{item}</span>
                  </div>
                ))}
              </div>
            </div>

            <div className="flex items-center justify-between rounded-xl border border-[#1e293b] bg-[#090d16] p-4">
              <div>
                <Label htmlFor="ai-enabled-toggle" className="text-sm font-medium text-[#f8fafc]">
                  Enable AI analysis for new scans
                </Label>
                <p className="mt-0.5 text-xs text-[#94a3b8]">
                  Generates advisory impact summaries and remediation steps after scan completion.
                </p>
              </div>
              <Switch
                id="ai-enabled-toggle"
                checked={isEnabled}
                onCheckedChange={setEnabledOverride}
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#1e293b] pt-4">
              <span className="font-mono text-xs text-[#94a3b8]">
                Last updated: {formatDate(config.updatedAt)}
              </span>
              <Button
                type="button"
                disabled={saving}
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
                Evidence is redacted before leaving the platform. External AI providers never
                receive raw tokens, cookies, or personal data.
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
              Redaction rules for Tokens, Cookies, Passwords, API keys, and Personal data are
              enforced server-side before any advisory prompt leaves the platform and cannot be
              disabled in v1.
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
