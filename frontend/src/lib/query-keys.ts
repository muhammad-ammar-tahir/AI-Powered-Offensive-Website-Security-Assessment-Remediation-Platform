import type { AuditLogsFilter } from '@/services/audit.service'
import type { FindingsFilter } from '@/services/findings.service'

export const queryKeys = {
  auth: {
    me: ['auth', 'me'] as const,
  },
  projects: {
    all: ['projects'] as const,
    list: () => ['projects', 'list'] as const,
    detail: (projectId: string) => ['projects', 'detail', projectId] as const,
    scope: (projectId: string) => ['projects', 'scope', projectId] as const,
    assessmentConfig: (projectId: string) => ['projects', 'assessment-config', projectId] as const,
  },
  scans: {
    all: ['scans'] as const,
    list: (projectId?: string) => ['scans', 'list', { projectId }] as const,
    detail: (scanId: string) => ['scans', 'detail', scanId] as const,
    events: (scanId: string) => ['scans', 'events', scanId] as const,
    artifacts: (scanId: string) => ['scans', 'artifacts', scanId] as const,
  },
  findings: {
    all: ['findings'] as const,
    list: (filters?: FindingsFilter) => ['findings', 'list', filters ?? {}] as const,
    detail: (findingId: string) => ['findings', 'detail', findingId] as const,
    evidence: (findingId: string) => ['findings', 'evidence', findingId] as const,
    aiAnalysis: (findingId: string) => ['findings', 'ai-analysis', findingId] as const,
    history: (findingId: string) => ['findings', 'history', findingId] as const,
    remediation: () => ['findings', 'remediation'] as const,
    retestDiff: (projectId?: string) => ['findings', 'retest-diff', { projectId }] as const,
  },
  reports: {
    all: ['reports'] as const,
    list: () => ['reports', 'list'] as const,
  },
  ai: {
    config: (actor: string) => ['ai', 'config', actor] as const,
  },
  audit: {
    all: ['audit'] as const,
    list: (filters?: AuditLogsFilter) => ['audit', 'list', filters ?? {}] as const,
  },
} as const
