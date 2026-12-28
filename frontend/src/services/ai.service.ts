import { z } from 'zod'
import { requireResponse, NotImplementedError } from '@/lib/errors'
import { apiClient } from '@/lib/api-client'
import { DEMO_AI_CONFIG, isDemo } from '@/mocks/demo-data'
import type { AiProviderConfig, AiProviderName, AiRedactionPolicy } from '@/types/domain'

export interface SaveAiConfigInput {
  provider: AiProviderName
  /** Write-once API key; sent once on save and never returned by the backend. */
  apiKey?: string
  baseUrl?: string
  redactionPolicy: AiRedactionPolicy
  enabled: boolean
}

export interface AiConnectionTestResult {
  ok: boolean
  latencyMs: number
  message: string
}

// Only this projection can enter the query cache.
const metadata = z.object({
  provider: z.enum(['gemini', 'groq', 'openrouter', 'ollama']),
  modelConfigured: z.boolean().default(false),
  maskedKey: z.enum(['', '••••••••']),
  updatedAt: z.iso.datetime({ offset: true }).nullable(),
  enabled: z.boolean(),
  state: z.enum(['empty', 'enabled', 'disabled', 'locked', 'revoked']),
  baseUrl: z.enum(['http://localhost:11434', 'http://127.0.0.1:11434']).nullable(),
  redactionPolicy: z.object({
    stripAuthHeaders: z.literal(true),
    maskCookies: z.literal(true),
    redactTokensAndKeys: z.literal(true),
    maskInternalIps: z.literal(true),
  }),
})
function safe(data: unknown) {
  const result = metadata.safeParse(data)
  requireResponse(result.success)
  return result.data
}
function findingPath(project: string, finding: string) {
  if (isDemo) throw new NotImplementedError('Analysis unavailable in demo mode')
  return '/projects/' + z.uuid().parse(project) + '/findings/' + z.uuid().parse(finding) + '/ai/'
}

const advisory = z
  .object({
    id: z.uuid(),
    finding_id: z.uuid(),
    revision: z.number().int().positive(),
    provider: metadata.shape.provider,
    model: z.string().min(1).max(200),
    input_digest: z.string().regex(/^[0-9a-f]{64}$/),
    prompt_version: z.literal('impact-v2'),
    state: z.enum(['pending', 'approved', 'rejected']),
    created_at: z.iso.datetime({ offset: true }),
    approved_at: z.iso.datetime({ offset: true }).nullable(),
    rejected_at: z.iso.datetime({ offset: true }).nullable(),
    guidance: z
      .object({
        summary: z.string().min(1).max(256),
        evidence_ids: z.array(z.literal('E1')).length(1),
        uncertainty: z.enum(['unknown', 'limited']),
        remediation: z
          .array(
            z
              .object({
                priority: z.enum(['high', 'medium', 'low']),
                action: z.string().min(1).max(256),
              })
              .strict(),
          )
          .min(1)
          .max(4),
        verification_steps: z.array(z.string().min(1).max(256)).min(1).max(5),
      })
      .strict(),
  })
  .strict()
function recommendation(data: unknown, finding: string) {
  const result = advisory.safeParse(data)
  requireResponse(result.success && result.data.finding_id === finding)
  return result.data
}

export const aiService = {
  async current(project: string, finding: string) {
    const { data } = await apiClient.get<unknown>(findingPath(project, finding) + 'recommendation')
    return data === null ? null : recommendation(data, finding)
  },
  async review(project: string, finding: string, id: string, decision: 'approve' | 'reject') {
    const { data } = await apiClient.post<unknown>(
      findingPath(project, finding) + 'recommendation/' + z.uuid().parse(id) + '/' + decision,
    )
    const result = recommendation(data, finding)
    requireResponse(
      result.id === id && result.state === (decision === 'approve' ? 'approved' : 'rejected'),
    )
    return result
  },
  async preview(project: string, finding: string, revision: number) {
    const { data } = await apiClient.post<unknown>(findingPath(project, finding) + 'preview')
    const result = z
      .object({
        provider: metadata.shape.provider,
        model: z.string().min(1).max(200),
        template: z.literal('impact-v2'),
        instructions: z.string().min(1).max(4096),
        content: z.string().min(1).max(4096),
        revision: z.literal(revision),
        ticket: z.string().regex(/^[a-f0-9]{64}$/),
      })
      .safeParse(data)
    requireResponse(result.success)
    return result.data
  },
  async decide(project: string, finding: string, ticket: string, consent: boolean) {
    const { data } = await apiClient.post<unknown>(
      findingPath(project, finding) + 'analyze',
      { ticket, consent },
      { timeout: 15000 },
    )
    return recommendation(data, finding)
  },
  async getConfig(): Promise<AiProviderConfig> {
    if (isDemo) return { ...DEMO_AI_CONFIG, _demo: true } as AiProviderConfig & { _demo: true }
    const { data } = await apiClient.get<AiProviderConfig>('/ai/config')
    return safe(data)
  },

  async saveConfig(payload: SaveAiConfigInput): Promise<AiProviderConfig> {
    if (isDemo) {
      return {
        provider: payload.provider,
        maskedKey:
          payload.provider === 'ollama'
            ? ''
            : payload.apiKey
              ? 'sk-••••••••'
              : DEMO_AI_CONFIG.maskedKey,
        updatedAt: new Date().toISOString(),
        redactionPolicy: payload.redactionPolicy,
        enabled: payload.enabled,
        _demo: true,
      } as AiProviderConfig & { _demo: true }
    }
    const { data } = await apiClient.put<AiProviderConfig>('/ai/config', payload)
    return safe(data)
  },

  async testConnection(
    config?: AiProviderConfig,
    consent = false,
  ): Promise<AiConnectionTestResult> {
    if (isDemo) {
      return {
        ok: true,
        latencyMs: 142,
        message: 'Provider reachable using stored credential',
        _demo: true,
      } as AiConnectionTestResult & { _demo: true }
    }
    if (!consent || !config?.modelConfigured || config.state !== 'enabled')
      throw new NotImplementedError('Provider check unavailable')
    const { data } = await apiClient.post<unknown>(
      '/ai/config/test',
      { provider: config.provider, consent },
      { timeout: 12000 },
    )
    const result = z
      .object({
        ok: z.boolean(),
        latencyMs: z.number().int().nonnegative(),
        message: z.enum([
          'available',
          'disabled',
          'locked',
          'unconfigured',
          'invalid_key',
          'quota',
          'timeout',
          'missing_model',
          'invalid_response',
          'too_large',
          'unavailable',
        ]),
      })
      .refine((value) => value.ok === (value.message === 'available'))
      .safeParse(data)
    requireResponse(result.success)
    return result.data
  },
  async stopConfig(action: 'disable' | 'revoke'): Promise<AiProviderConfig> {
    if (isDemo) throw new NotImplementedError('Demo settings are read only')
    return safe((await apiClient.patch('/ai/config', { action })).data)
  },

  async deleteConfig(): Promise<void> {
    if (isDemo) return
    await apiClient.delete('/ai/config')
  },
}
