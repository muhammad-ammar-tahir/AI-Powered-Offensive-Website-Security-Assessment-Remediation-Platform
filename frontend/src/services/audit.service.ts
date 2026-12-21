import { apiClient } from '@/lib/api-client'
import { demoArray } from '@/lib/demo'
import { requireResponse } from '@/lib/errors'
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
    const logs: AuditLog[] = []
    const seen = new Set<string>()
    let cursor: string | undefined
    do {
      const { data } = await apiClient.get<{
        items: BackendAuditLog[]
        next_cursor: string | null
      }>('/audit-logs', { params: { action: filters?.action, cursor, limit: 100 } })
      requireResponse(Array.isArray(data?.items))
      for (const item of data.items) {
        requireResponse(
          typeof item?.id === 'string' &&
            typeof item.actor_email === 'string' &&
            typeof item.timestamp === 'string' &&
            typeof item.action === 'string' &&
            typeof item.target === 'string' &&
            typeof item.ip === 'string' &&
            (item.result === 'success' || item.result === 'failure'),
        )
        if (filters?.actor && !item.actor_email.toLowerCase().includes(filters.actor.toLowerCase()))
          continue
        if (filters?.result && item.result !== filters.result) continue
        logs.push({
          id: item.id,
          timestamp: item.timestamp,
          actor: { id: item.actor_id ?? 'system', name: item.actor_email, email: item.actor_email },
          action: item.action,
          target: item.target,
          ip: item.ip,
          result: item.result,
        })
      }
      if (data.next_cursor === null) break
      requireResponse(
        typeof data.next_cursor === 'string' &&
          data.next_cursor &&
          !seen.has(data.next_cursor) &&
          seen.size < 999,
      )
      cursor = data.next_cursor
      seen.add(cursor)
    } while (cursor)
    return logs
  },
}
