import { QueryClient } from '@tanstack/react-query'
import { http, HttpResponse } from 'msw'
import { afterAll, beforeAll, expect, it, vi } from 'vitest'

import { apiClient } from '@/lib/api-client'
import { queryKeys } from '@/lib/query-keys'
import { aiService } from './ai.service'
import { server } from '../../tests/mocks/server'

vi.mock('@/mocks/demo-data', () => ({ isDemo: false }))

beforeAll(() => {
  apiClient.defaults.baseURL = 'http://localhost/api/v1'
  server.listen({ onUnhandledFrame: 'error' })
})
afterAll(() => {
  server.resetHandlers()
  server.close()
})

it('keeps credentials and unexpected fields out of cached metadata and errors', async () => {
  const client = new QueryClient()
  const marker = crypto.randomUUID()
  const url = 'http://localhost/api/v1/ai/config'
  const redactionPolicy = {
    stripAuthHeaders: true,
    maskCookies: true,
    redactTokensAndKeys: true,
    maskInternalIps: true,
  }
  const metadata = {
    modelConfigured: false,
    provider: 'gemini',
    redactionPolicy,
    updatedAt: '2026-12-24T00:00:00Z',
    enabled: false,
    state: 'disabled',
    maskedKey: '••••••••',
    baseUrl: null,
  }
  server.use(
    http.put(url, async ({ request }) => {
      const body = await request.json()
      if (!body || typeof body !== 'object' || !('apiKey' in body) || body.apiKey !== marker)
        return new HttpResponse(null, { status: 400 })
      return HttpResponse.json({ ...metadata, apiKey: marker, encrypted_api_key: marker })
    }),
    http.get(url, () => HttpResponse.json({ ...metadata, maskedKey: marker })),
  )
  const saved = await aiService.saveConfig({
    provider: 'gemini',
    enabled: false,
    redactionPolicy,
    apiKey: marker,
  })
  client.setQueryData(queryKeys.ai.config('fixture'), saved)
  expect(
    JSON.stringify(
      client
        .getQueryCache()
        .getAll()
        .map((q) => q.state),
    ).includes(marker),
  ).toBe(false)
  expect(saved).toEqual(metadata)
  expect(client.getQueryData(queryKeys.ai.config('other-head'))).toBeUndefined()
  const failure = await aiService.getConfig().catch((e: unknown) => e)
  expect(failure).toMatchObject({ status: 502 })
  expect(JSON.stringify(failure).includes(marker)).toBe(false)
  await expect(aiService.testConnection()).rejects.toThrow()
  client.clear()
  // A response completing after logout must not recreate the old identity's cache.
  client.setQueriesData({ queryKey: queryKeys.ai.config('fixture'), exact: true }, saved)
  expect(client.getQueryCache().getAll()).toHaveLength(0)
})

it('checks only explicitly enabled settings and displays bounded availability codes', async () => {
  const config = {
    provider: 'gemini',
    modelConfigured: true,
    state: 'enabled',
    enabled: true,
    maskedKey: '••••••••',
    updatedAt: null,
    redactionPolicy: {
      stripAuthHeaders: true,
      maskCookies: true,
      redactTokensAndKeys: true,
      maskInternalIps: true,
    },
  } as const
  let calls = 0
  server.use(
    http.post('http://localhost/api/v1/ai/config/test', async ({ request }) => {
      calls++
      expect(await request.json()).toEqual({ provider: 'gemini', consent: true })
      return HttpResponse.json({
        ok: false,
        message: calls === 1 ? 'quota' : 'arbitrary provider output',
        latencyMs: 12,
      })
    }),
  )
  await expect(aiService.testConnection({ ...config, state: 'disabled' })).rejects.toThrow()
  await expect(aiService.testConnection(config)).rejects.toThrow()
  expect(calls).toBe(0)
  expect(await aiService.testConnection(config, true)).toEqual({
    ok: false,
    message: 'quota',
    latencyMs: 12,
  })
  await expect(aiService.testConnection(config, true)).rejects.toMatchObject({ status: 502 })
  expect(calls).toBe(2)
})

it('withholds a preview ticket if the reviewed revision changed', async () => {
  const project = crypto.randomUUID()
  const finding = crypto.randomUUID()
  const path = 'http://localhost/api/v1/projects/' + project + '/findings/' + finding + '/ai/'
  let sends = 0
  server.use(
    http.post(path + 'preview', () =>
      HttpResponse.json({
        provider: 'ollama',
        model: 'fixture',
        template: 'impact-v2',
        instructions: 'Use the reviewed summary.',
        content: '{"synthetic":true}',
        ticket: 'a'.repeat(64),
        revision: 2,
      }),
    ),
    http.post(path + 'analyze', () => {
      sends++
      return new HttpResponse(null, { status: 403 })
    }),
  )
  await expect(aiService.preview(project, finding, 1)).rejects.toMatchObject({ status: 502 })
  await expect(aiService.preview(project, finding, 2)).resolves.toMatchObject({ revision: 2 })
  expect(sends).toBe(0)
})

it('rejects mismatched evidence or workflow fields in advisory responses', async () => {
  const project = crypto.randomUUID(),
    finding = crypto.randomUUID()
  const url =
    'http://localhost/api/v1/projects/' + project + '/findings/' + finding + '/ai/recommendation'
  const advice = {
    id: crypto.randomUUID(),
    finding_id: finding,
    revision: 1,
    provider: 'gemini',
    model: 'fixture',
    input_digest: 'a'.repeat(64),
    prompt_version: 'impact-v2',
    state: 'pending',
    created_at: '2026-12-24T00:00:00Z',
    approved_at: null,
    rejected_at: null,
    guidance: {
      summary: 'The available observation is insufficient to establish impact.',
      evidence_ids: ['E1'],
      uncertainty: 'unknown',
      remediation: [{ priority: 'high', action: 'Document any remaining gaps in coverage.' }],
      verification_steps: ['Check unaffected behavior with a negative control.'],
    },
  }
  server.use(http.get(url, () => HttpResponse.json(advice)))
  expect(await aiService.current(project, finding)).toEqual(advice)
  for (const extra of [{ status: 'fixed' }, { evidence_ids: ['E2'] }]) {
    server.use(
      http.get(url, () =>
        HttpResponse.json({ ...advice, guidance: { ...advice.guidance, ...extra } }),
      ),
    )
    await expect(aiService.current(project, finding)).rejects.toMatchObject({ status: 502 })
  }
})
