import { apiClient } from '@/lib/api-client'
import { demoArray } from '@/lib/demo'
import { DEMO_AUDIT_LOGS, isDemo } from '@/mocks/demo-data'
import type { AuditLog, AuditResult } from '@/types/domain'

export interface AuditLogsFilter {
  actor?: string
  action?: string
  result?: AuditResult
}

interface BackendAuditLog {
  id: string
  timestamp: string
  actor_id?: string | null
  actor_email: string
  action: string
  target: string
  ip: string
  result: AuditResult
  details?: Record<string, unknown> | null
}

export const auditService = {
  async list(filters?: AuditLogsFilter): Promise<AuditLog[]> {
    if (isDemo) {
      const filtered = DEMO_AUDIT_LOGS.filter((log) => {
        if (filters?.actor && !log.actor.name.toLowerCase().includes(filters.actor.toLowerCase())) {
          return false
        }
        if (filters?.action && !log.action.includes(filters.action)) return false
        if (filters?.result && log.result !== filters.result) return false
        return true
      })
      return demoArray(filtered)
    }
    const { data } = await apiClient.get<AuditLog[] | { items: BackendAuditLog[] }>(
      '/audit-logs',
      { params: filters },
    )
    if (Array.isArray(data)) return data
    return data.items.map((item) => ({
      id: item.id,
      timestamp: item.timestamp,
      actor: {
        id: item.actor_id ?? 'system',
        name: item.actor_email,
        email: item.actor_email,
        role: 'head',
      },
      action: item.action,
      target: item.target,
      ip: item.ip,
      result: item.result,
      details: item.details ?? undefined,
    }))
  },
}
