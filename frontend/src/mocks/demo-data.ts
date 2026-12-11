import type {
  AiFindingAnalysis,
  AiProviderConfig,
  AssessmentConfig,
  AuditLog,
  AuthorizedScope,
  Finding,
  FindingEvidence,
  FindingHistoryEvent,
  Project,
  RemediationTask,
  Report,
  RetestDiffItem,
  ScanArtifact,
  ScanEvent,
  ScanJob,
  User,
} from '@/types/domain'

export const isDemo = import.meta.env.VITE_DEMO_MODE === 'true'

export const DEMO_USER: User = {
  id: 'usr-head-001',
  email: 'elena.vance@aegis.internal',
  name: 'Elena Vance',
  role: 'head',
}

export const DEMO_DEVELOPER_USER: User = {
  id: 'usr-dev-014',
  email: 'marcus.chen@aegis.internal',
  name: 'Marcus Chen',
  role: 'developer',
}

export const DEMO_PROJECTS: Project[] = [
  {
    id: 'prj-auth-gw',
    name: 'Core Auth Gateway',
    url: 'https://auth.example.internal',
    environment: 'production',
    owner: 'Identity Platform Team',
    status: 'active',
    scopeSummary: 'auth.example.internal · 2 CIDRs · ports 443, 8443',
    createdAt: '2026-10-14T09:00:00Z',
    lastScanAt: '2026-12-05T07:45:00Z',
  },
  {
    id: 'prj-billing-api',
    name: 'Billing Ledger API v2',
    url: 'https://billing-api.staging.example.internal',
    environment: 'staging',
    owner: 'FinOps Engineering',
    status: 'active',
    scopeSummary: 'billing-api.staging.example.internal · 1 CIDR · port 443',
    createdAt: '2026-11-02T14:20:00Z',
    lastScanAt: '2026-12-04T19:10:00Z',
  },
  {
    id: 'prj-webhook-disp',
    name: 'Webhook Dispatcher',
    url: 'https://hooks.dev.example.internal',
    environment: 'development',
    owner: 'Integrations Core',
    status: 'pending_scope',
    scopeSummary: 'hooks.dev.example.internal · port 8080',
    createdAt: '2026-12-01T11:30:00Z',
    lastScanAt: null,
  },
]

export const DEMO_SCOPES: Record<string, AuthorizedScope> = {
  'prj-auth-gw': {
    projectId: 'prj-auth-gw',
    domains: ['auth.example.internal', '*.auth.example.internal'],
    cidrs: ['10.24.10.0/24', '10.24.11.0/24'],
    ports: [443, 8443],
    paths: ['/oauth2', '/oidc', '/api/v1/sessions'],
    approved: true,
    approvedBy: 'Elena Vance',
    approvedAt: '2026-10-14T09:15:00Z',
  },
  'prj-billing-api': {
    projectId: 'prj-billing-api',
    domains: ['billing-api.staging.example.internal'],
    cidrs: ['10.30.4.0/24'],
    ports: [443],
    paths: ['/v2/invoices', '/v2/payments', '/healthz'],
    approved: true,
    approvedBy: 'Elena Vance',
    approvedAt: '2026-11-02T14:35:00Z',
  },
  'prj-webhook-disp': {
    projectId: 'prj-webhook-disp',
    domains: ['hooks.dev.example.internal'],
    cidrs: [],
    ports: [8080],
    paths: ['/webhooks'],
    approved: false,
    approvedBy: null,
    approvedAt: null,
  },
}

export const DEMO_ASSESSMENT_CONFIGS: Record<string, AssessmentConfig> = {
  'prj-auth-gw': {
    depth: 'deep',
    profile: 'active',
    modules: ['nmap', 'httpx', 'zap', 'nuclei', 'semgrep', 'testssl'],
    concurrency: 6,
    durationSeconds: 7200,
    rateLimit: 40,
  },
  'prj-billing-api': {
    depth: 'blackbox',
    profile: 'passive',
    modules: ['httpx', 'nuclei', 'testssl'],
    concurrency: 4,
    durationSeconds: 3600,
    rateLimit: 20,
  },
}

export const DEMO_SCAN_JOBS: ScanJob[] = [
  {
    id: 'scn-8492',
    projectId: 'prj-auth-gw',
    depth: 'deep',
    profile: 'active',
    status: 'running',
    stage: 'Active HTTP Probing',
    startedAt: '2026-12-05T08:12:00Z',
    finishedAt: null,
    progress: 64,
  },
]

export const DEMO_SCAN_EVENTS: ScanEvent[] = [
  {
    jobId: 'scn-8492',
    timestamp: '2026-12-05T08:12:05Z',
    scanner: 'scope-guard',
    level: 'info',
    message: 'Verified DNS resolution for auth.example.internal -> 10.24.10.14 (in scope)',
  },
  {
    jobId: 'scn-8492',
    timestamp: '2026-12-05T08:14:22Z',
    scanner: 'httpx',
    level: 'info',
    message: 'Discovered 18 active endpoints under /oauth2 and /api/v1/sessions',
  },
  {
    jobId: 'scn-8492',
    timestamp: '2026-12-05T08:19:40Z',
    scanner: 'nuclei',
    level: 'warn',
    message: 'Confirmed reflected parameter behavior on /search?q= (template: reflected-xss)',
  },
]

export const DEMO_SCAN_ARTIFACTS: ScanArtifact[] = [
  {
    id: 'art-001',
    jobId: 'scn-8492',
    kind: 'log',
    path: '/artifacts/scn-8492/nuclei-events.jsonl',
    hash: 'sha256:9f86d081884c7d659a2feaa0c55ad015',
  },
]

export const DEMO_FINDINGS: Finding[] = [
  {
    id: 'FND-1042',
    projectId: 'prj-auth-gw',
    title: 'Reflected Cross-Site Scripting in /search',
    severity: 'critical',
    status: 'open',
    confidence: 'confirmed',
    component: 'GET /search?q=',
    scanner: 'nuclei',
    firstSeen: '2026-12-01T10:15:00Z',
    lastSeen: '2026-12-05T08:19:40Z',
    assignedTo: 'Marcus Chen',
    regressed: false,
  },
  {
    id: 'FND-1041',
    projectId: 'prj-auth-gw',
    title: 'OAuth2 redirect_uri Wildcard Prefix Bypass',
    severity: 'critical',
    status: 'in_remediation',
    confidence: 'confirmed',
    component: 'GET /oauth2/authorize',
    scanner: 'zap-active',
    firstSeen: '2026-11-28T16:00:00Z',
    lastSeen: '2026-12-05T08:18:10Z',
    assignedTo: 'Marcus Chen',
    regressed: true,
  },
  {
    id: 'FND-1039',
    projectId: 'prj-billing-api',
    title: 'Broken Object Level Authorization on Invoice Export',
    severity: 'critical',
    status: 'open',
    confidence: 'confirmed',
    component: 'GET /v2/invoices/{id}/pdf',
    scanner: 'ffuf-authz',
    firstSeen: '2026-12-03T11:20:00Z',
    lastSeen: '2026-12-04T19:15:00Z',
    assignedTo: 'Priya Nair',
  },
  {
    id: 'FND-1036',
    projectId: 'prj-billing-api',
    title: 'JWT Algorithm Confusion (RS256/HS256) Accepted',
    severity: 'high',
    status: 'open',
    confidence: 'potential',
    component: 'POST /v2/payments/verify',
    scanner: 'jwt-tool',
    firstSeen: '2026-12-02T09:10:00Z',
    lastSeen: '2026-12-04T19:12:00Z',
  },
  {
    id: 'FND-1034',
    projectId: 'prj-auth-gw',
    title: 'Session Fixation Across Privilege Escalation',
    severity: 'high',
    status: 'in_remediation',
    confidence: 'confirmed',
    component: 'POST /api/v1/sessions/elevate',
    scanner: 'zap-active',
    firstSeen: '2026-11-20T14:00:00Z',
    lastSeen: '2026-12-04T08:30:00Z',
    assignedTo: 'Marcus Chen',
  },
  {
    id: 'FND-1031',
    projectId: 'prj-billing-api',
    title: 'Server-Side Request Forgery via Webhook Callback',
    severity: 'high',
    status: 'fixed',
    confidence: 'confirmed',
    component: 'POST /v2/payments/webhook',
    scanner: 'nuclei',
    firstSeen: '2026-11-15T12:40:00Z',
    lastSeen: '2026-12-01T15:00:00Z',
    assignedTo: 'Priya Nair',
  },
  {
    id: 'FND-1028',
    projectId: 'prj-auth-gw',
    title: 'Missing Rate Limiting on Password Reset Endpoint',
    severity: 'medium',
    status: 'open',
    confidence: 'confirmed',
    component: 'POST /api/v1/sessions/reset',
    scanner: 'ffuf-rate',
    firstSeen: '2026-11-25T10:00:00Z',
    lastSeen: '2026-12-05T08:15:00Z',
  },
  {
    id: 'FND-1025',
    projectId: 'prj-billing-api',
    title: 'Permissive CORS Origin Reflection with Credentials',
    severity: 'medium',
    status: 'open',
    confidence: 'potential',
    component: 'OPTIONS /v2/invoices',
    scanner: 'nuclei',
    firstSeen: '2026-11-29T08:45:00Z',
    lastSeen: '2026-12-04T19:11:00Z',
  },
  {
    id: 'FND-1021',
    projectId: 'prj-auth-gw',
    title: 'Verbose Stack Trace Exposed on Malformed JSON',
    severity: 'medium',
    status: 'fixed',
    confidence: 'confirmed',
    component: 'POST /oidc/token',
    scanner: 'httpx',
    firstSeen: '2026-11-10T17:20:00Z',
    lastSeen: '2026-11-28T09:00:00Z',
  },
  {
    id: 'FND-1018',
    projectId: 'prj-auth-gw',
    title: 'Session Cookie Missing SameSite=Strict Attribute',
    severity: 'low',
    status: 'accepted_risk',
    confidence: 'confirmed',
    component: 'Set-Cookie: sid',
    scanner: 'nuclei',
    firstSeen: '2026-10-18T11:00:00Z',
    lastSeen: '2026-12-05T08:13:00Z',
  },
  {
    id: 'FND-1015',
    projectId: 'prj-billing-api',
    title: 'Strict-Transport-Security max-age Below 1 Year',
    severity: 'low',
    status: 'open',
    confidence: 'confirmed',
    component: 'HTTP Response Headers',
    scanner: 'httpx',
    firstSeen: '2026-11-04T13:15:00Z',
    lastSeen: '2026-12-04T19:10:00Z',
  },
  {
    id: 'FND-1010',
    projectId: 'prj-auth-gw',
    title: 'OpenID Connect Discovery Metadata Exposed',
    severity: 'info',
    status: 'open',
    confidence: 'informational',
    component: 'GET /.well-known/openid-configuration',
    scanner: 'httpx',
    firstSeen: '2026-10-14T09:30:00Z',
    lastSeen: '2026-12-05T08:12:30Z',
  },
]

export const DEMO_EVIDENCE: Record<string, FindingEvidence[]> = {
  'FND-1042': [
    {
      findingId: 'FND-1042',
      kind: 'request_response',
      content:
        'GET /search?q=%3Csvg%20onload%3Dalert(1)%3E HTTP/1.1\nHost: auth.example.internal\nAuthorization: Bearer [REDACTED]\nCookie: sid=[REDACTED]\n\nHTTP/1.1 200 OK\nContent-Type: text/html; charset=utf-8\n\n<p>Results for: <svg onload=alert(1)></p>',
      redacted: ['Cookie', 'Authorization header'],
      highlightedPayload: '<svg onload=alert(1)>',
    },
    {
      findingId: 'FND-1042',
      kind: 'scanner_output',
      content:
        '[nuclei] [reflected-xss] [critical] https://auth.example.internal/search?q=%3Csvg%20onload%3Dalert(1)%3E\nMatcher: response body contains unescaped <svg onload=alert(1)>',
      redacted: [],
    },
    {
      findingId: 'FND-1042',
      kind: 'repro_steps',
      content:
        '1. Send GET /search?q=<svg onload=alert(1)> to auth.example.internal.\n2. Observe unencoded payload reflected in HTML response body.',
      redacted: [],
    },
  ],
}

export const DEMO_AI_ANALYSIS: Record<string, AiFindingAnalysis> = {
  'FND-1042': {
    findingId: 'FND-1042',
    impact:
      'An attacker can craft a malicious search link that executes arbitrary JavaScript in the victim’s authenticated browser session on auth.example.internal, risking OAuth token theft and session hijacking.',
    priorityRationale:
      'Exposed on a public authentication gateway with confirmed unencoded reflection in text/html responses.',
    remediationSteps: [
      'Apply context-aware HTML entity encoding to the `q` query parameter before rendering inside the search results template.',
      "Enforce a strict Content-Security-Policy header (`script-src 'self'`) to block inline event handlers.",
      'Mark session cookies with `HttpOnly` and `SameSite=Lax` to limit script access.',
    ],
    verificationInstructions:
      'Re-run the Nuclei `reflected-xss` template against `/search?q=` and confirm `<svg onload=alert(1)>` is returned HTML-encoded (`&lt;svg...`) with CSP headers present.',
  },
}

export const DEMO_FINDING_HISTORY: Record<string, FindingHistoryEvent[]> = {
  'FND-1042': [
    {
      id: 'hist-1',
      findingId: 'FND-1042',
      event: 'First detected',
      actor: 'nuclei-worker-02',
      timestamp: '2026-12-01T10:15:00Z',
    },
    {
      id: 'hist-2',
      findingId: 'FND-1042',
      event: 'Assigned to Marcus Chen',
      actor: 'Elena Vance',
      timestamp: '2026-12-02T11:19:00Z',
    },
  ],
  'FND-1041': [
    {
      id: 'hist-3',
      findingId: 'FND-1041',
      event: 'First detected',
      actor: 'zap-active-01',
      timestamp: '2026-11-28T16:00:00Z',
    },
    {
      id: 'hist-4',
      findingId: 'FND-1041',
      event: 'Assigned to Marcus Chen',
      actor: 'Elena Vance',
      timestamp: '2026-11-29T09:10:00Z',
    },
    {
      id: 'hist-5',
      findingId: 'FND-1041',
      event: 'Fix attempted',
      actor: 'Marcus Chen',
      timestamp: '2026-12-02T15:30:00Z',
    },
    {
      id: 'hist-6',
      findingId: 'FND-1041',
      event: 'Regressed on retest',
      actor: 'zap-active-03',
      timestamp: '2026-12-05T08:18:10Z',
    },
  ],
}

export const DEMO_REPORTS: Report[] = [
  {
    id: 'rep-2026-q4-exec',
    projectId: 'prj-auth-gw',
    type: 'executive',
    title: 'Q4 Security Posture Summary — Core Auth Gateway',
    dateRange: '2026-11-01 to 2026-12-05',
    formats: ['html', 'pdf'],
    status: 'ready',
    progress: 100,
    summarySnippet:
      'Controlled deep assessment of auth.example.internal identified 2 critical findings requiring immediate remediation and 1 regressed OAuth2 redirect bypass.',
    severityCounts: { critical: 2, high: 2, medium: 2, low: 1, info: 1 },
  },
  {
    id: 'rep-2026-billing-tech',
    projectId: 'prj-billing-api',
    type: 'technical',
    title: 'Technical Findings & Remediation Dossier — Billing API v2',
    dateRange: '2026-11-15 to 2026-12-04',
    formats: ['html', 'pdf'],
    status: 'ready',
    progress: 100,
    summarySnippet:
      'Full request/response evidence and scanner artifacts for Billing Ledger API v2 across 12 normalized endpoints.',
    severityCounts: { critical: 1, high: 2, medium: 1, low: 1, info: 0 },
  },
  {
    id: 'rep-2026-monthly-digest',
    projectId: 'prj-auth-gw',
    type: 'executive',
    title: 'Monthly Compliance & Risk Digest — December 2026',
    dateRange: '2026-12-01 to 2026-12-09',
    formats: ['html', 'pdf'],
    status: 'ready',
    progress: 100,
    summarySnippet:
      'Executive overview of open risk posture, SLA adherence, and verified remediation progress across authorized production scope.',
    severityCounts: { critical: 3, high: 3, medium: 3, low: 2, info: 1 },
  },
  {
    id: 'rep-2026-retest-gen',
    projectId: 'prj-billing-api',
    type: 'technical',
    title: 'Billing-API-v2 Remediation Verification Pack',
    dateRange: '2026-12-04 to 2026-12-09',
    formats: ['html', 'pdf'],
    status: 'generating',
    progress: 64,
    summarySnippet: 'Compiling scanner diff artifacts and redacted HTTP transcripts...',
    severityCounts: { critical: 1, high: 1, medium: 1, low: 0, info: 0 },
  },
]

export const DEMO_RETEST_DIFFS: RetestDiffItem[] = [
  {
    findingId: 'FND-1031',
    projectId: 'prj-billing-api',
    title: 'Server-Side Request Forgery via Webhook Callback',
    severity: 'high',
    baselineStatus: 'Open',
    currentStatus: 'Fixed',
    diffState: 'fixed',
    changed: true,
    verificationNote:
      'Nuclei ssrf-callback check returned 403 Forbidden on outbound metadata probe.',
  },
  {
    findingId: 'FND-1021',
    projectId: 'prj-auth-gw',
    title: 'Verbose Stack Trace Exposed on Malformed JSON',
    severity: 'medium',
    baselineStatus: 'Open',
    currentStatus: 'Fixed',
    diffState: 'fixed',
    changed: true,
    verificationNote: 'httpx malformed-json probe returned sanitized 400 JSON error.',
  },
  {
    findingId: 'FND-1041',
    projectId: 'prj-auth-gw',
    title: 'OAuth2 redirect_uri Wildcard Prefix Bypass',
    severity: 'critical',
    baselineStatus: 'Fixed',
    currentStatus: 'Open',
    diffState: 'regressed',
    changed: true,
    verificationNote:
      'zap-active retest observed wildcard subdomain accepted again on /oauth2/authorize.',
  },
  {
    findingId: 'FND-1042',
    projectId: 'prj-auth-gw',
    title: 'Reflected Cross-Site Scripting in /search',
    severity: 'critical',
    baselineStatus: 'Open',
    currentStatus: 'Open',
    diffState: 'unresolved',
    changed: false,
    verificationNote: 'Payload <svg onload=alert(1)> still reflected unencoded in response.',
  },
  {
    findingId: 'FND-1018',
    projectId: 'prj-auth-gw',
    title: 'Session Cookie Missing SameSite=Strict Attribute',
    severity: 'low',
    baselineStatus: 'Open',
    currentStatus: 'Accepted Risk',
    diffState: 'accepted_risk',
    changed: true,
    verificationNote: 'Head of Security accepted risk for legacy SSO compatibility.',
  },
]

export const DEMO_REMEDIATION_TASKS: RemediationTask[] = [
  {
    id: 'rem-001',
    findingId: 'FND-1041',
    assignee: 'Marcus Chen',
    status: 'in_progress',
  },
  {
    id: 'rem-002',
    findingId: 'FND-1031',
    assignee: 'Priya Nair',
    status: 'verified',
  },
]

export const DEMO_AI_CONFIG: AiProviderConfig = {
  provider: 'gemini',
  maskedKey: 'sk-••••••••••••4f9a',
  updatedAt: '2026-12-01T16:40:00Z',
  redactionPolicy: {
    stripAuthHeaders: true,
    maskCookies: true,
    redactTokensAndKeys: true,
    maskInternalIps: true,
  },
  enabled: true,
}

export const DEMO_AUDIT_LOGS: AuditLog[] = [
  {
    id: 'aud-9005',
    timestamp: '2026-12-05T08:12:00Z',
    actor: DEMO_USER,
    action: 'scan.started',
    target: 'Core Auth Gateway (scn-8492)',
    ip: '10.20.1.14',
    result: 'success',
  },
  {
    id: 'aud-9004',
    timestamp: '2026-12-04T19:08:00Z',
    actor: DEMO_USER,
    action: 'scope.approved',
    target: 'Billing Ledger API v2 (prj-billing-api)',
    ip: '10.20.1.14',
    result: 'success',
  },
  {
    id: 'aud-9003',
    timestamp: '2026-12-03T15:42:10Z',
    actor: DEMO_DEVELOPER_USER,
    action: 'ai_config.access_denied',
    target: 'AI Provider Settings',
    ip: '10.20.4.88',
    result: 'failure',
  },
  {
    id: 'aud-9002',
    timestamp: '2026-12-02T11:19:00Z',
    actor: DEMO_USER,
    action: 'finding.assigned',
    target: 'FND-1042 -> Marcus Chen',
    ip: '10.20.1.14',
    result: 'success',
  },
  {
    id: 'aud-9001',
    timestamp: '2026-12-01T16:40:00Z',
    actor: DEMO_USER,
    action: 'ai_config.updated',
    target: 'Provider: gemini',
    ip: '10.20.1.14',
    result: 'success',
  },
]
