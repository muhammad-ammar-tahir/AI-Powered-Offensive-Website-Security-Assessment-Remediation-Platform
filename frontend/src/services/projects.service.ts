import { apiClient } from '@/lib/api-client'
import type { ProjectFormValues, ScopeFormValues } from '@/lib/zod-schemas'
import { DEMO_PROJECTS, DEMO_SCOPES, isDemo } from '@/mocks/demo-data'
import type { AuthorizedScope, Project } from '@/types/domain'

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

const BLOCKED_CIDR_PREFIXES = ['127.', '169.254.', '0.']

export const projectsService = {
  async list(): Promise<Project[]> {
    if (isDemo) return DEMO_PROJECTS
    const { data } = await apiClient.get<Project[]>('/projects')
    return data
  },

  async getById(projectId: string): Promise<Project> {
    if (isDemo) {
      const found = DEMO_PROJECTS.find((p) => p.id === projectId)
      if (!found) throw new Error(`Project ${projectId} not found`)
      return found
    }
    const { data } = await apiClient.get<Project>(`/projects/${projectId}`)
    return data
  },

  async create(payload: ProjectFormValues): Promise<Project> {
    if (isDemo) {
      return {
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
    }
    const { data } = await apiClient.post<Project>('/projects', payload)
    return data
  },

  async remove(projectId: string): Promise<void> {
    if (isDemo) return
    await apiClient.delete(`/projects/${projectId}`)
  },

  async validateDns(url: string): Promise<DnsValidationResult> {
    if (isDemo) {
      const hostname = new URL(url).hostname
      return {
        hostname,
        resolvedIps: ['10.24.10.14'],
        reachable: true,
        noOutOfScopeRedirects: true,
        privateRangeDeclared: true,
      }
    }
    const { data } = await apiClient.post<DnsValidationResult>('/projects/validate-dns', { url })
    return data
  },

  async validateScope(projectId: string, scope: ScopeFormValues): Promise<ScopeValidationResult> {
    if (isDemo) {
      const hasBlocked = scope.cidrs.some((c) =>
        BLOCKED_CIDR_PREFIXES.some((prefix) => c.startsWith(prefix)),
      )
      return {
        dnsResolves: scope.domains.length > 0,
        noOutOfScopeRedirects: scope.domains.length > 0,
        privateRangeDeclared: scope.cidrs.length > 0,
        noBlockedDestinations: !hasBlocked,
      }
    }
    const { data } = await apiClient.post<ScopeValidationResult>(
      `/projects/${projectId}/scope/validate`,
      scope,
    )
    return data
  },

  async getScope(projectId: string): Promise<AuthorizedScope> {
    if (isDemo) {
      return (
        DEMO_SCOPES[projectId] ?? {
          projectId,
          domains: [],
          cidrs: [],
          ports: [443],
          paths: ['/'],
          approved: false,
          approvedBy: null,
          approvedAt: null,
        }
      )
    }
    const { data } = await apiClient.get<AuthorizedScope>(`/projects/${projectId}/scope`)
    return data
  },

  async approveScope(projectId: string, scope: ScopeFormValues): Promise<AuthorizedScope> {
    if (isDemo) {
      return {
        projectId,
        ...scope,
        approved: true,
        approvedBy: 'Elena Vance',
        approvedAt: new Date().toISOString(),
      }
    }
    const { data } = await apiClient.post<AuthorizedScope>(
      `/projects/${projectId}/scope/approve`,
      scope,
    )
    return data
  },
}
