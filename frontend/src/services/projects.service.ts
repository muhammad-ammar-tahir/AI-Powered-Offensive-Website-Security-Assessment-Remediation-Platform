import { apiClient } from '@/lib/api-client'
import { demoArray } from '@/lib/demo'
import { NotFoundError, NotImplementedError, requireResponse, ServerError } from '@/lib/errors'
import { StoredConfigSchema, type ProjectFormValues, type ScopeFormValues } from '@/lib/zod-schemas'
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
  revision?: number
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
  revision?: number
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
    (c) => c.startsWith('10.') || c.startsWith('192.168.') || /^172\.(1[6-9]|2\d|3[0-1])\./.test(c),
  )
}

type SavedConfig = AssessmentConfig & { updatedAt?: string }
type ConfigResponse = AssessmentConfig & { project_id?: string; updated_at?: string }

function savedConfig(raw: ConfigResponse, id: string): SavedConfig {
  const config = readConfig(raw, id)
  return typeof raw.updated_at === 'string' ? { ...config, updatedAt: raw.updated_at } : config
}

function readConfig(raw: AssessmentConfig & { project_id?: string }, id: string) {
  const parsed = StoredConfigSchema.safeParse(raw)
  requireResponse(parsed.success && (raw.project_id === undefined || raw.project_id === id))
  return parsed.data
}

function mapBackendProject(raw: BackendProject, expectedId?: string): Project {
  const createdAt = raw?.createdAt ?? raw?.created_at
  requireResponse(
    typeof raw?.id === 'string' &&
      raw.id &&
      (!expectedId || expectedId === raw.id) &&
      typeof raw.name === 'string' &&
      typeof raw.url === 'string' &&
      URL.canParse(raw.url) &&
      typeof raw.environment === 'string' &&
      ['active', 'paused', 'pending_scope', 'archived'].includes(raw.status) &&
      typeof createdAt === 'string' &&
      Number.isFinite(Date.parse(createdAt)),
  )
  return {
    id: raw.id,
    name: raw.name,
    url: raw.url,
    environment: raw.environment,
    owner: raw.owner ?? raw.owner_id ?? 'Unassigned',
    ownerId: raw.owner_id ?? undefined,
    status: raw.status,
    scopeSummary: raw.scopeSummary ?? raw.scope_summary ?? new URL(raw.url).hostname,
    createdAt,
    lastScanAt: raw.lastScanAt ?? raw.last_scan_at ?? null,
  }
}

function mapBackendScope(raw: BackendScope, fallbackProjectId: string): AuthorizedScope {
  const projectId = raw?.projectId ?? raw?.project_id ?? fallbackProjectId
  requireResponse(
    projectId === fallbackProjectId &&
      typeof raw?.approved === 'boolean' &&
      [raw.domains, raw.cidrs, raw.paths].every(
        (values) => Array.isArray(values) && values.every((v) => typeof v === 'string'),
      ) &&
      Array.isArray(raw.ports) &&
      raw.ports.every(Number.isInteger),
  )
  return {
    projectId,
    domains: raw.domains ?? [],
    cidrs: raw.cidrs ?? [],
    ports: raw.ports ?? [],
    paths: raw.paths ?? [],
    approved: raw.approved,
    approvedBy: raw.approvedBy ?? raw.approved_by ?? null,
    approvedAt: raw.approvedAt ?? raw.approved_at ?? null,
  }
}

export const projectsService = {
  async list(signal?: AbortSignal): Promise<Project[]> {
    if (isDemo) return demoArray(DEMO_PROJECTS)
    const projects: Project[] = []
    const ids = new Set<string>()
    let pageSize = 100
    for (let page = 1; page <= 1000; page++) {
      const { data } = await apiClient.get<
        | BackendProject[]
        | {
            items: BackendProject[]
            total: number
            page: number
            page_size: number
          }
      >('/projects', { signal, params: { page, page_size: pageSize } })
      if (Array.isArray(data)) {
        requireResponse(page === 1)
        return data.map((item) => mapBackendProject(item))
      }
      requireResponse(
        Array.isArray(data?.items) &&
          Number.isInteger(data.total) &&
          data.total >= 0 &&
          (data.page === page ||
            (data.page === undefined && data.items.length === data.total && page === 1)),
      )
      for (const item of data.items) {
        const project = mapBackendProject(item)
        requireResponse(!ids.has(project.id))
        ids.add(project.id)
        projects.push(project)
      }
      if (projects.length === data.total) return projects
      requireResponse(
        projects.length < data.total && data.items.length === data.page_size && data.page_size > 0,
      )
      pageSize = data.page_size
    }
    throw new ServerError(502, 'Project pagination exceeded limit')
  },

  async getById(projectId: string): Promise<Project> {
    if (isDemo) {
      const found = DEMO_PROJECTS.find((p) => p.id === projectId)
      if (!found) throw new NotFoundError(`Project ${projectId} not found`)
      return { ...found, _demo: true } as Project & { _demo: true }
    }
    const { data } = await apiClient.get<BackendProject>(`/projects/${projectId}`)
    return mapBackendProject(data, projectId)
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
    const { name, url, environment, description } = payload
    const { data } = await apiClient.patch<BackendProject>(`/projects/${projectId}`, {
      name,
      url,
      environment,
      description,
    })
    return mapBackendProject(data, projectId)
  },

  async getAssessmentConfig(projectId: string): Promise<SavedConfig | null> {
    if (isDemo) {
      const cfg = DEMO_ASSESSMENT_CONFIGS[projectId]
      return cfg ? ({ ...cfg, _demo: true } as AssessmentConfig & { _demo: true }) : null
    }
    try {
      const { data } = await apiClient.get<ConfigResponse>(`/projects/${projectId}/scan-config`)
      return savedConfig(data, projectId)
    } catch (err) {
      if (
        err instanceof NotFoundError &&
        err.message === 'Scan configuration not found for project'
      )
        return null
      throw err
    }
  },

  async saveScanConfig(
    projectId: string,
    config: SavedConfig,
    expectedUpdatedAt: string | null = config.updatedAt ?? null,
  ): Promise<SavedConfig> {
    if (isDemo) {
      DEMO_ASSESSMENT_CONFIGS[projectId] = config
      return config
    }
    const path = `/projects/${projectId}/scan-config`
    const body = readConfig(config, projectId)
    const { data } = expectedUpdatedAt
      ? await apiClient.put<ConfigResponse>(path, body, {
          params: { expected_updated_at: expectedUpdatedAt },
        })
      : await apiClient.put<ConfigResponse>(path, body)
    return savedConfig(data, projectId)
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

  async saveScope(
    projectId: string,
    scope: ScopeFormValues,
  ): Promise<AuthorizedScope & { revision?: number }> {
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
    const revision = data?.revision
    requireResponse(
      data?.project_id === projectId &&
        data.approved === false &&
        typeof revision === 'number' &&
        Number.isSafeInteger(revision) &&
        revision > 0,
    )
    return { ...mapBackendScope(data, projectId), revision }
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
      { allow_private: allowPrivate },
    )

    requireResponse(data && typeof data === 'object')
    if (typeof data.dnsResolves === 'boolean') {
      requireResponse(
        [data.noOutOfScopeRedirects, data.privateRangeDeclared, data.noBlockedDestinations].every(
          (v) => typeof v === 'boolean',
        ),
      )
      return {
        dnsResolves: data.dnsResolves,
        noOutOfScopeRedirects: Boolean(data.noOutOfScopeRedirects),
        privateRangeDeclared: Boolean(data.privateRangeDeclared),
        noBlockedDestinations: Boolean(data.noBlockedDestinations),
        details: data.details,
      }
    }

    requireResponse(
      typeof data.valid === 'boolean' &&
        Array.isArray(data.checks) &&
        data.checks.every((c) => typeof c?.passed === 'boolean' && typeof c.name === 'string') &&
        Array.isArray(data.errors) &&
        data.errors.every((e) => typeof e === 'string'),
    )
    const byName = new Map(data.checks.map((c) => [c.name, c.passed]))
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

  async approveScope(
    projectId: string,
    scope: ScopeFormValues,
    validatedRevision?: number,
  ): Promise<AuthorizedScope> {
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
    const revision =
      validatedRevision ?? (await projectsService.saveScope(projectId, scope)).revision
    requireResponse(typeof revision === 'number' && Number.isSafeInteger(revision) && revision > 0)
    const { data } = await apiClient.post<BackendScope>(`/projects/${projectId}/scope/approve`, {
      allow_private: hasPrivateCidr(scope.cidrs),
      expected_revision: revision,
    })
    requireResponse(data?.approved === true && data.revision === revision + 1)
    return mapBackendScope(data, projectId)
  },
}
