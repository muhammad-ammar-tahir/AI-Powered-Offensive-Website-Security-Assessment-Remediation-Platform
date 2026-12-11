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

export const aiService = {
  async getConfig(): Promise<AiProviderConfig> {
    if (isDemo) return { ...DEMO_AI_CONFIG, _demo: true } as AiProviderConfig & { _demo: true }
    const { data } = await apiClient.get<AiProviderConfig>('/ai/config')
    return data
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
    return data
  },

  async testConnection(): Promise<AiConnectionTestResult> {
    if (isDemo) {
      return {
        ok: true,
        latencyMs: 142,
        message: 'Provider reachable using stored credential',
        _demo: true,
      } as AiConnectionTestResult & { _demo: true }
    }
    const { data } = await apiClient.post<AiConnectionTestResult>('/ai/config/test')
    return data
  },

  async deleteConfig(): Promise<void> {
    if (isDemo) return
    await apiClient.delete('/ai/config')
  },
}
