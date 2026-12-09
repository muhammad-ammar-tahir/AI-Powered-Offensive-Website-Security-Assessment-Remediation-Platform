import { apiClient } from '@/lib/api-client'
import { DEMO_AUDIT_LOGS, isDemo } from '@/mocks/demo-data'
import type { AuditLog, AuditResult } from '@/types/domain'

export interface AuditLogsFilter {
  actor?: string
  action?: string
  result?: AuditResult
}

export const auditService = {
  async list(filters?: AuditLogsFilter): Promise<AuditLog[]> {
    if (isDemo) {
      return DEMO_AUDIT_LOGS.filter((log) => {
        if (filters?.actor && !log.actor.name.toLowerCase().includes(filters.actor.toLowerCase())) {
          return false
        }
        if (filters?.action && !log.action.includes(filters.action)) return false
        if (filters?.result && log.result !== filters.result) return false
        return true
      })
    }
    const { data } = await apiClient.get<AuditLog[]>('/audit-logs', { params: filters })
    return data
  },
}
