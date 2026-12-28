export type UserRole = 'head' | 'developer'

export interface User {
  id: string
  email: string
  name: string
  role: UserRole
}

export type ProjectEnvironment = 'production' | 'staging' | 'development'
export type ProjectStatus = 'active' | 'paused' | 'pending_scope' | 'archived'

export interface Project {
  id: string
  name: string
  url: string
  environment: ProjectEnvironment
  owner: string
  ownerId?: string
  status: ProjectStatus
  scopeSummary: string
  createdAt: string
  lastScanAt: string | null
}

export interface Asset {
  id: string
  projectId: string
  kind: 'domain' | 'cidr' | 'url'
  value: string
  verified: boolean
}

export interface AuthorizedScope {
  projectId: string
  domains: string[]
  cidrs: string[]
  ports: number[]
  paths: string[]
  approved: boolean
  approvedBy: string | null
  approvedAt: string | null
}

export type ScanDepth = 'blackbox' | 'deep'
export type ScanProfile = 'passive' | 'active' | 'custom'
export type ScanJobStatus = 'queued' | 'running' | 'completed' | 'failed' | 'aborted'
export type ScanExecutionMode = 'orchestration_test' | 'simulation' | 'real'

export interface ScanResultSummary {
  mode: ScanExecutionMode
  coverage?: 'unavailable'
  execution_path?: 'local_fixture' | 'fake_supervisor' | 'rejected'
  findings_count: number
  is_security_assessment: boolean
  result_label?: string
  error?: string
}

export interface AssessmentConfig {
  depth: ScanDepth
  profile: ScanProfile
  modules: string[]
  concurrency: number
  durationSeconds: number
  rateLimit: number
}

export interface ScanJob {
  cleanupAttempts?: number
  cleanupStatus?: 'awaiting_terminal' | 'pending' | 'completed' | null
  id: string
  projectId: string
  depth: ScanDepth
  profile: ScanProfile
  status: ScanJobStatus
  execution_mode?: ScanExecutionMode
  stage: string
  startedAt: string
  finishedAt: string | null
  progress: number
  result_summary?: ScanResultSummary | null
}

export type ScanEventLevel = 'info' | 'warn' | 'error'

export interface ScanEvent {
  event_id?: string
  jobId: string
  timestamp: string
  created_at?: string
  scanner: string
  level: ScanEventLevel
  message: string
}

export interface ScanArtifact {
  id: string
  jobId: string
  kind: 'log' | 'screenshot' | 'raw_output' | 'har'
  path: string
  hash: string
}

export type FindingSeverity = 'critical' | 'high' | 'medium' | 'low' | 'info'
export type FindingStatus = 'open' | 'in_remediation' | 'fixed' | 'accepted_risk'
export type FindingConfidence = 'confirmed' | 'potential' | 'informational'

export interface Finding {
  id: string
  projectId: string
  title: string
  severity: FindingSeverity
  status: FindingStatus
  confidence: FindingConfidence
  component: string
  scanner: string
  firstSeen: string
  lastSeen: string
  assignedTo?: string
  regressed?: boolean
}

export type EvidenceKind = 'request_response' | 'screenshot' | 'scanner_output' | 'repro_steps'

export interface FindingEvidence {
  findingId: string
  kind: EvidenceKind
  content: string
  redacted: string[]
  highlightedPayload?: string
}

export interface AiFindingAnalysis {
  findingId: string
  impact: string
  priorityRationale: string
  remediationSteps: string[]
  verificationInstructions: string
}

export interface FindingHistoryEvent {
  id: string
  findingId: string
  event: string
  actor: string
  timestamp: string
}

export type AiProviderName = 'gemini' | 'groq' | 'openrouter' | 'ollama'

export interface AiRedactionPolicy {
  stripAuthHeaders: boolean
  maskCookies: boolean
  redactTokensAndKeys: boolean
  maskInternalIps: boolean
}

export interface AiProviderConfig {
  provider: AiProviderName
  modelConfigured?: boolean
  maskedKey: string
  updatedAt: string | null
  state?: 'empty' | 'locked' | 'revoked' | 'enabled' | 'disabled'
  baseUrl?: string | null
  redactionPolicy: AiRedactionPolicy
  enabled?: boolean
}

export type ReportType = 'executive' | 'technical'
export type ReportFormat = 'html' | 'pdf'
export type ReportStatus = 'ready' | 'generating' | 'failed'

export interface Report {
  id: string
  projectId: string
  type: ReportType
  title: string
  dateRange: string
  formats: ReportFormat[]
  status: ReportStatus
  progress?: number
  summarySnippet?: string
  severityCounts?: Record<FindingSeverity, number>
}

export type RetestDiffState = 'fixed' | 'unresolved' | 'regressed' | 'accepted_risk'

export interface RetestDiffItem {
  findingId: string
  projectId: string
  title: string
  severity: FindingSeverity
  baselineStatus: string
  currentStatus: string
  diffState: RetestDiffState
  changed: boolean
  verificationNote: string
}

export type RemediationStatus = 'pending' | 'in_progress' | 'ready_for_retest' | 'verified'

export interface RemediationTask {
  id: string
  findingId: string
  assignee: string
  status: RemediationStatus
}

export type AuditResult = 'success' | 'failure'

export interface AuditLog {
  id: string
  timestamp: string
  actor: Omit<User, 'role'> & { role?: UserRole }
  action: string
  target: string
  ip: string
  result: AuditResult
}

/**
 * WebSocket Scan Event Envelope
 *
 * All live scan telemetry from `VITE_WS_URL` must conform to one of these
 * four discriminated union variants. The frontend must never fabricate or
 * infer fields outside this contract.
 */
export type WebSocketScanEvent =
  | {
      type: 'scan.stage'
      payload: {
        jobId: string
        stage: string
        progress: number
        status: ScanJobStatus
      }
    }
  | {
      type: 'scan.log'
      event_id?: string
      payload: ScanEvent
    }
  | {
      type: 'scan.finding'
      payload: Finding
    }
  | {
      type: 'scan.completed'
      payload: {
        jobId: string
        status: Exclude<ScanJobStatus, 'queued' | 'running'>
        finishedAt: string
      }
    }
