import { apiClient } from '@/lib/api-client'
import { demoArray } from '@/lib/demo'
import { NotFoundError, NotImplementedError } from '@/lib/errors'
import type { ProjectFormValues, ScopeFormValues } from '@/lib/zod-schemas'
import { DEMO_ASSESSMENT_CONFIGS, DEMO_PROJECTS, DEMO_SCOPES, isDemo } from '@/mocks/demo-data'
import type { AssessmentConfig, AuthorizedScope, Project } from '@/types/domain'

export interface CreateProjectInput extends ProjectFormValues {
  assessmentConfig?: AssessmentConfig
}

export type UpdateProjectInput = Partial<CreateProjectInput>

export interface DnsValidationResult {
  hostname: string
  resolvedIps: string[]
  reachable: boolean
  noOutOfScopeRedirects: boolean
  privateRangeDeclared: boolean
}

export interface ScopeValidationResult {
  dnsResolves: boolean
  noOutOfScopeRedirects: boolean
  privateRangeDeclared: boolean
  noBlockedDestinations: boolean
  details?: string
}

interface BackendProject {
  id: string
  name: string
  url: string
  environment: Project['environment']
  owner?: string
  owner_id?: string | null
  status: Project['status']
  scopeSummary?: string
  scope_summary?: string | null
  createdAt?: string
  created_at?: string
  lastScanAt?: string | null
  last_scan_at?: string | null
}

interface BackendScope {
  id?: string
  projectId?: string
  project_id?: string
  domains: string[]
  cidrs: string[]
  ports: number[]
  paths: string[]
  approved: boolean
  approvedBy?: string | null
  approved_by?: string | null
  approvedAt?: string | null
  approved_at?: string | null
}

interface BackendScopeValidation {
  valid?: boolean
  checks?: Array<{ name: string; passed: boolean; detail: string }>
  errors?: string[]
  dnsResolves?: boolean
  noOutOfScopeRedirects?: boolean
  privateRangeDeclared?: boolean
  noBlockedDestinations?: boolean
  details?: string
}

const BLOCKED_CIDR_PREFIXES = ['127.', '169.254.', '0.']

function hasPrivateCidr(cidrs: string[]): boolean {
  return cidrs.some(
    (c) =>
      c.startsWith('10.') ||
      c.startsWith('192.168.') ||
      /^172\.(1[6-9]|2\d|3[0-1])\./.test(c),
  )
}

function mapBackendProject(raw: BackendProject): Project {
  return {
    id: raw.id,
    name: raw.name,
    url: raw.url,
    environment: raw.environment,
    owner: raw.owner ?? (raw.owner_id ? 'Security Head' : 'Unassigned'),
    status: raw.status,
    scopeSummary: raw.scopeSummary ?? raw.scope_summary ?? new URL(raw.url).hostname,
    createdAt: raw.createdAt ?? raw.created_at ?? new Date().toISOString(),
    lastScanAt: raw.lastScanAt ?? raw.last_scan_at ?? null,
  }
}

function mapBackendScope(raw: BackendScope, fallbackProjectId: string): AuthorizedScope {
  return {
    projectId: raw.projectId ?? raw.project_id ?? fallbackProjectId,
    domains: raw.domains ?? [],
    cidrs: raw.cidrs ?? [],
    ports: raw.ports ?? [],
    paths: raw.paths ?? [],
    approved: Boolean(raw.approved),
    approvedBy: raw.approvedBy ?? raw.approved_by ?? null,
    approvedAt: raw.approvedAt ?? raw.approved_at ?? null,
  }
}

export const projectsService = {
  async list(): Promise<Project[]> {
    if (isDemo) return demoArray(DEMO_PROJECTS)
    const { data } = await apiClient.get<BackendProject[] | { items: BackendProject[] }>(
      '/projects',
    )
    const items = Array.isArray(data) ? data : data.items
    return items.map(mapBackendProject)
  },

  async getById(projectId: string): Promise<Project> {
    if (isDemo) {
      const found = DEMO_PROJECTS.find((p) => p.id === projectId)
      if (!found) throw new NotFoundError(`Project ${projectId} not found`)
      return { ...found, _demo: true } as Project & { _demo: true }
    }
    const { data } = await apiClient.get<BackendProject>(`/projects/${projectId}`)
    return mapBackendProject(data)
  },

  async create(payload: CreateProjectInput): Promise<Project> {
    if (isDemo) {
      const created: Project = {
        id: `prj-${Date.now().toString(36)}`,
        name: payload.name,
        url: payload.url,
        environment: payload.environment,
        owner: payload.owner,
        status: 'pending_scope',
        scopeSummary: new URL(payload.url).hostname,
        createdAt: new Date().toISOString(),
        lastScanAt: null,
      }
      DEMO_PROJECTS.unshift(created)
      if (payload.assessmentConfig) {
        DEMO_ASSESSMENT_CONFIGS[created.id] = payload.assessmentConfig
      }
      return { ...created, _demo: true } as Project & { _demo: true }
    }

    const { data } = await apiClient.post<BackendProject>('/projects', {
      name: payload.name,
      url: payload.url,
      environment: payload.environment,
      description: payload.description,
    })
    return mapBackendProject(data)
  },

  async update(projectId: string, payload: UpdateProjectInput): Promise<Project> {
    if (isDemo) {
      const idx = DEMO_PROJECTS.findIndex((p) => p.id === projectId)
      if (idx === -1) throw new NotFoundError(`Project ${projectId} not found`)
      const updated = { ...DEMO_PROJECTS[idx], ...payload }
      DEMO_PROJECTS[idx] = updated
      return { ...updated, _demo: true } as Project & { _demo: true }
    }
    const { data } = await apiClient.patch<BackendProject>(`/projects/${projectId}`, payload)
    return mapBackendProject(data)
  },

  async getAssessmentConfig(projectId: string): Promise<AssessmentConfig | null> {
    if (isDemo) {
      const cfg = DEMO_ASSESSMENT_CONFIGS[projectId]
      return cfg ? ({ ...cfg, _demo: true } as AssessmentConfig & { _demo: true }) : null
    }
    try {
      const { data } = await apiClient.get<AssessmentConfig | null>(
        `/projects/${projectId}/scan-config`,
      )
      return data
    } catch (err) {
      if (err instanceof NotFoundError) return null
      throw err
    }
  },

  async saveScanConfig(projectId: string, config: AssessmentConfig): Promise<AssessmentConfig> {
    if (isDemo) {
      DEMO_ASSESSMENT_CONFIGS[projectId] = config
      return config
    }
    const { data } = await apiClient.put<AssessmentConfig>(
      `/projects/${projectId}/scan-config`,
      config,
    )
    return data
  },

  async remove(projectId: string): Promise<void> {
    if (isDemo) return
    await apiClient.delete(`/projects/${projectId}`)
  },

  async validateDns(url: string): Promise<DnsValidationResult> {
    const hostname = new URL(url).hostname
    if (isDemo) {
      return {
        hostname,
        resolvedIps: ['10.24.10.14'],
        reachable: true,
        noOutOfScopeRedirects: true,
        privateRangeDeclared: true,
        _demo: true,
      } as DnsValidationResult & { _demo: true }
    }
    try {
      const { data } = await apiClient.post<DnsValidationResult>('/projects/validate-dns', { url })
      return data
    } catch (err) {
      if (err instanceof NotFoundError || err instanceof NotImplementedError) {
        throw new NotImplementedError('DNS validation is not available yet on this server')
      }
      throw err
    }
  },

  async saveScope(projectId: string, scope: ScopeFormValues): Promise<AuthorizedScope> {
    if (isDemo) {
      const saved: AuthorizedScope = {
        projectId,
        ...scope,
        approved: false,
        approvedBy: null,
        approvedAt: null,
      }
      DEMO_SCOPES[projectId] = saved
      return saved
    }
    const { data } = await apiClient.put<BackendScope>(`/projects/${projectId}/scope`, scope)
    return mapBackendScope(data, projectId)
  },

  async validateScope(projectId: string, scope: ScopeFormValues): Promise<ScopeValidationResult> {
    if (isDemo) {
      // DEMO ONLY. Backend enforces the real scope policy. Never trust this.
      const hasBlocked = scope.cidrs.some((c) =>
        BLOCKED_CIDR_PREFIXES.some((prefix) => c.startsWith(prefix)),
      )
      return {
        dnsResolves: scope.domains.length > 0,
        noOutOfScopeRedirects: scope.domains.length > 0,
        privateRangeDeclared: scope.cidrs.length > 0,
        noBlockedDestinations: !hasBlocked,
        _demo: true,
      } as ScopeValidationResult & { _demo: true }
    }

    const allowPrivate = hasPrivateCidr(scope.cidrs)
    const { data } = await apiClient.post<BackendScopeValidation>(
      `/projects/${projectId}/scope/validate`,
      { ...scope, allow_private: allowPrivate },
    )

    if (typeof data.dnsResolves === 'boolean') {
      return {
        dnsResolves: data.dnsResolves,
        noOutOfScopeRedirects: Boolean(data.noOutOfScopeRedirects),
        privateRangeDeclared: Boolean(data.privateRangeDeclared),
        noBlockedDestinations: Boolean(data.noBlockedDestinations),
        details: data.details,
      }
    }

    const byName = new Map((data.checks ?? []).map((c) => [c.name, c.passed]))
    return {
      dnsResolves: byName.get('dns_resolves') ?? false,
      noOutOfScopeRedirects: Boolean(data.valid),
      privateRangeDeclared: byName.get('private_ranges') ?? false,
      noBlockedDestinations: byName.get('blocked_destinations') ?? false,
      details: data.errors?.join('; '),
    }
  },

  async getScope(projectId: string): Promise<AuthorizedScope> {
    if (isDemo) {
      const scope = DEMO_SCOPES[projectId] ?? {
        projectId,
        domains: [],
        cidrs: [],
        ports: [443],
        paths: ['/'],
        approved: false,
        approvedBy: null,
        approvedAt: null,
      }
      return { ...scope, _demo: true } as AuthorizedScope & { _demo: true }
    }
    const { data } = await apiClient.get<BackendScope>(`/projects/${projectId}/scope`)
    return mapBackendScope(data, projectId)
  },

  async approveScope(projectId: string, scope: ScopeFormValues): Promise<AuthorizedScope> {
    if (isDemo) {
      const approvedScope: AuthorizedScope = {
        projectId,
        ...scope,
        approved: true,
        approvedBy: 'Elena Vance',
        approvedAt: new Date().toISOString(),
      }
      DEMO_SCOPES[projectId] = approvedScope
      const target = DEMO_PROJECTS.find((p) => p.id === projectId)
      if (target) {
        target.status = 'active'
      }
      return { ...approvedScope, _demo: true } as AuthorizedScope & { _demo: true }
    }
    await apiClient.put(`/projects/${projectId}/scope`, scope)
    const { data } = await apiClient.post<BackendScope>(
      `/projects/${projectId}/scope/approve`,
      { allow_private: hasPrivateCidr(scope.cidrs) },
    )
    return mapBackendScope(data, projectId)
  },
}
