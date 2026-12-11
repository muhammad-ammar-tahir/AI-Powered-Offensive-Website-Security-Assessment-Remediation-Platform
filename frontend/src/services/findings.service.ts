import { apiClient } from '@/lib/api-client'
import { NotFoundError } from '@/lib/errors'
import {
  DEMO_AI_ANALYSIS,
  DEMO_EVIDENCE,
  DEMO_FINDINGS,
  DEMO_FINDING_HISTORY,
  DEMO_REMEDIATION_TASKS,
  DEMO_RETEST_DIFFS,
  isDemo,
} from '@/mocks/demo-data'
import type {
  AiFindingAnalysis,
  Finding,
  FindingConfidence,
  FindingEvidence,
  FindingHistoryEvent,
  FindingSeverity,
  FindingStatus,
  RemediationTask,
  RetestDiffItem,
} from '@/types/domain'

export interface FindingsFilter {
  projectId?: string
  severity?: FindingSeverity
  status?: FindingStatus
  confidence?: FindingConfidence
  scanner?: string
  page?: number
  pageSize?: number
}

function demoArray<T>(items: T[]): T[] & { _demo: true } {
  return Object.assign([...items], { _demo: true as const })
}

export const findingsService = {
  async list(filters?: FindingsFilter): Promise<Finding[]> {
    if (isDemo) {
      const filtered = DEMO_FINDINGS.filter((f) => {
        if (filters?.projectId && f.projectId !== filters.projectId) return false
        if (filters?.severity && f.severity !== filters.severity) return false
        if (filters?.status && f.status !== filters.status) return false
        if (filters?.confidence && f.confidence !== filters.confidence) return false
        if (filters?.scanner && f.scanner !== filters.scanner) return false
        return true
      })
      if (filters?.page !== undefined && filters?.pageSize !== undefined) {
        const start = (Math.max(1, filters.page) - 1) * filters.pageSize
        return demoArray(filtered.slice(start, start + filters.pageSize))
      }
      return demoArray(filtered)
    }
    const { data } = await apiClient.get<Finding[]>('/findings', { params: filters })
    return data
  },

  async getById(findingId: string): Promise<Finding> {
    if (isDemo) {
      const found = DEMO_FINDINGS.find((f) => f.id === findingId)
      if (!found) throw new NotFoundError(`Finding ${findingId} not found`)
      return { ...found, _demo: true } as Finding & { _demo: true }
    }
    const { data } = await apiClient.get<Finding>(`/findings/${findingId}`)
    return data
  },

  async getEvidence(findingId: string): Promise<FindingEvidence[]> {
    if (isDemo) {
      const items = DEMO_EVIDENCE[findingId] ?? [
        {
          findingId,
          kind: 'scanner_output',
          content: `Normalized scanner evidence record for ${findingId}`,
          redacted: ['Authorization header'],
        },
      ]
      return demoArray(items)
    }
    const { data } = await apiClient.get<FindingEvidence[]>(`/findings/${findingId}/evidence`)
    return data
  },

  async getAiAnalysis(findingId: string): Promise<AiFindingAnalysis | null> {
    if (isDemo) {
      const analysis = DEMO_AI_ANALYSIS[findingId] ?? {
        findingId,
        impact:
          'Advisory impact summary generated from normalized scanner evidence for this finding.',
        priorityRationale: 'Prioritized based on confirmed exposure and affected component.',
        remediationSteps: [
          'Validate input and enforce strict output encoding or authorization checks.',
          'Add regression test coverage for the affected endpoint.',
        ],
        verificationInstructions: 'Re-run the originating scanner module against the target.',
      }
      return { ...analysis, _demo: true } as AiFindingAnalysis & { _demo: true }
    }
    const { data } = await apiClient.get<AiFindingAnalysis | null>(
      `/findings/${findingId}/ai-analysis`,
    )
    return data
  },

  async getHistory(findingId: string): Promise<FindingHistoryEvent[]> {
    if (isDemo) {
      const finding = DEMO_FINDINGS.find((f) => f.id === findingId)
      const items =
        DEMO_FINDING_HISTORY[findingId] ??
        (finding
          ? [
              {
                id: `hist-${findingId}-1`,
                findingId,
                event: 'First detected',
                actor: finding.scanner,
                timestamp: finding.firstSeen,
              },
            ]
          : [])
      return demoArray(items)
    }
    const { data } = await apiClient.get<FindingHistoryEvent[]>(`/findings/${findingId}/history`)
    return data
  },

  async updateStatus(findingId: string, status: FindingStatus): Promise<Finding> {
    if (isDemo) {
      const found = DEMO_FINDINGS.find((f) => f.id === findingId)
      if (!found) throw new NotFoundError(`Finding ${findingId} not found`)
      return { ...found, status, _demo: true } as Finding & { _demo: true }
    }
    const { data } = await apiClient.patch<Finding>(`/findings/${findingId}`, { status })
    return data
  },

  async assign(findingId: string, assignee: string): Promise<RemediationTask> {
    if (isDemo) {
      return {
        id: `rem-${Date.now().toString(36)}`,
        findingId,
        assignee,
        status: 'pending',
        _demo: true,
      } as RemediationTask & { _demo: true }
    }
    const { data } = await apiClient.post<RemediationTask>(`/findings/${findingId}/assign`, {
      assignee,
    })
    return data
  },

  async listRemediationTasks(): Promise<RemediationTask[]> {
    if (isDemo) return demoArray(DEMO_REMEDIATION_TASKS)
    const { data } = await apiClient.get<RemediationTask[]>('/remediation-tasks')
    return data
  },

  async getRetestDiff(projectId?: string): Promise<RetestDiffItem[]> {
    if (isDemo) {
      const items = projectId
        ? DEMO_RETEST_DIFFS.filter((item) => item.projectId === projectId)
        : DEMO_RETEST_DIFFS
      return demoArray(items)
    }
    const { data } = await apiClient.get<RetestDiffItem[]>('/retest/diff', {
      params: projectId ? { projectId } : undefined,
    })
    return data
  },
}
