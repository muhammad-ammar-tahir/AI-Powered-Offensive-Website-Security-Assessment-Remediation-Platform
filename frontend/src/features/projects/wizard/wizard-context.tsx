import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'

import { useQueryClient } from '@tanstack/react-query'

import { useAuth } from '@/features/auth'
import { HttpError } from '@/lib/errors'
import { queryKeys } from '@/lib/query-keys'
import { isDemo } from '@/mocks/demo-data'
import { projectsService } from '@/services/projects.service'
import type { AssessmentConfigValues, ProjectFormValues, ScopeFormValues } from '@/lib/zod-schemas'
import type { DnsValidationResult, ScopeValidationResult } from '@/services/projects.service'

const PREFIX =
  import.meta.env.VITE_RELEASE === 'true'
    ? 'aegis:release:wizard:v2'
    : isDemo
      ? 'aegis:demo:wizard:v2'
      : 'aegis:api:wizard:v2'

export type WizardStepSlug = 'details' | 'scope' | 'config' | 'review'

export interface WizardState {
  baseUpdatedAt: string | null
  projectId: string | null
  details: ProjectFormValues
  scope: ScopeFormValues
  config: AssessmentConfigValues
  impactAcknowledged: boolean
  dnsValidation: DnsValidationResult | null
  scopeValidation: ScopeValidationResult | null
}

const DEFAULT_STATE: WizardState = {
  baseUpdatedAt: null,
  projectId: null,
  details: {
    name: '',
    url: '',
    owner: '',
    environment: 'staging',
    description: '',
  },
  scope: {
    domains: [],
    cidrs: [],
    ports: [443],
    paths: [],
  },
  config: {
    depth: 'blackbox',
    profile: 'passive',
    modules: ['httpx', 'nuclei', 'testssl'],
    concurrency: 4,
    durationSeconds: 3600,
    rateLimit: 20,
  },
  impactAcknowledged: false,
  dnsValidation: null,
  scopeValidation: null,
}

function loadInitialState(prefix: string, key: string, initial: WizardState): WizardState {
  try {
    // A history entry identifies a registration before Step 1 assigns a project.
    const projectId = initial.projectId ?? sessionStorage.getItem(key + ':project')
    const raw = sessionStorage.getItem(projectId ? prefix + projectId : key)
    if (!raw) return initial
    const draft = JSON.parse(raw) as WizardState
    if (projectId && draft.projectId !== projectId) return initial
    // Never rebase unsaved edits onto a newer server version after reload.
    return {
      ...initial,
      ...draft,
      details: { ...draft.details, owner: initial.details.owner },
      baseUpdatedAt: draft.baseUpdatedAt ?? null,
      config: { ...initial.config, ...draft.config },
    }
  } catch {
    return initial
  }
}

interface WizardContextValue {
  state: WizardState
  setProjectId: (projectId: string) => void
  setDetails: (details: ProjectFormValues) => void
  setScope: (scope: ScopeFormValues) => void
  setConfig: (config: AssessmentConfigValues) => void
  setImpactAcknowledged: (acknowledged: boolean) => void
  setDnsValidation: (result: DnsValidationResult | null) => void
  setScopeValidation: (result: ScopeValidationResult | null) => void
  clearDraft: (id?: string) => void
  discardDraft: () => void
  saveConfig: (id: string, config: AssessmentConfigValues) => Promise<void>
}

const WizardContext = createContext<WizardContextValue | null>(null)

interface WizardProps {
  children: ReactNode
  draftId?: string
  projectId?: string
  saved?: (AssessmentConfigValues & { updatedAt?: string }) | null
}

export function WizardProvider(props: WizardProps) {
  const { currentUser } = useAuth()
  if (!currentUser) return null
  const prefix = JSON.stringify([PREFIX, currentUser.id]) + ':'
  const storageKey = prefix + (props.projectId ?? props.draftId)
  return <DraftProvider key={storageKey} prefix={prefix} storageKey={storageKey} {...props} />
}

function DraftProvider({
  children,
  storageKey,
  prefix,
  projectId,
  saved,
}: WizardProps & { storageKey: string; prefix: string }) {
  const client = useQueryClient()
  const { currentUser } = useAuth()
  const owner =
    currentUser?.name.trim() && currentUser.name.trim().length >= 2
      ? currentUser.name
      : (currentUser?.email ?? '')
  const [initial] = useState(() => ({
    ...DEFAULT_STATE,
    details: { ...DEFAULT_STATE.details, owner },
    projectId: projectId ?? null,
    baseUpdatedAt: saved?.updatedAt ?? null,
    config: saved ?? DEFAULT_STATE.config,
  }))
  const [state, setState] = useState(() => loadInitialState(prefix, storageKey, initial))

  useEffect(() => {
    if (state === initial) return
    try {
      const key = state.projectId ? prefix + state.projectId : storageKey
      sessionStorage.setItem(key, JSON.stringify(state))
      if (!projectId && state.projectId) {
        sessionStorage.setItem(storageKey + ':project', state.projectId)
        sessionStorage.removeItem(storageKey)
      }
    } catch {
      // The form remains usable when session storage is unavailable.
    }
  }, [state, initial, storageKey, prefix, projectId])

  const setProjectId = useCallback((projectId: string) => {
    setState((prev) => ({ ...prev, projectId }))
  }, [])

  const setDetails = useCallback((details: ProjectFormValues) => {
    setState((prev) => ({ ...prev, details }))
  }, [])

  const setScope = useCallback((scope: ScopeFormValues) => {
    setState((prev) => ({ ...prev, scope }))
  }, [])

  const setConfig = useCallback((config: AssessmentConfigValues) => {
    setState((prev) => ({ ...prev, config }))
  }, [])

  const setImpactAcknowledged = useCallback((impactAcknowledged: boolean) => {
    setState((prev) => ({ ...prev, impactAcknowledged }))
  }, [])

  const setDnsValidation = useCallback((dnsValidation: DnsValidationResult | null) => {
    setState((prev) => ({ ...prev, dnsValidation }))
  }, [])

  const setScopeValidation = useCallback((scopeValidation: ScopeValidationResult | null) => {
    setState((prev) => ({ ...prev, scopeValidation }))
  }, [])

  const saveConfig = async (id: string, config: AssessmentConfigValues) => {
    const savedConfig = await projectsService.saveScanConfig(id, config, state.baseUpdatedAt)
    const queryKey = queryKeys.projects.assessmentConfig(id)
    // A GET started before this PUT must never replace the acknowledged values.
    await client.cancelQueries({ queryKey, exact: true })
    client.setQueryData(queryKey, savedConfig)
    clearDraft(id)
  }

  const clearDraft = useCallback(
    (id?: string) => {
      try {
        if (id) sessionStorage.removeItem(prefix + id)
        sessionStorage.removeItem(storageKey + ':project')
        sessionStorage.removeItem(storageKey)
      } catch {
        // A storage failure must not turn a successful save into a failed save.
      }
    },
    [prefix, storageKey],
  )

  return (
    <WizardContext.Provider
      value={{
        state,
        setProjectId,
        setDetails,
        setScope,
        setConfig,
        setImpactAcknowledged,
        setDnsValidation,
        setScopeValidation,
        saveConfig,
        clearDraft,
        discardDraft: () => {
          if (!state.projectId) return
          sessionStorage.removeItem(prefix + state.projectId)
          sessionStorage.removeItem(storageKey + ':project')
          window.location.assign('/projects/' + state.projectId + '?edit=settings')
        },
      }}
    >
      {children}
    </WizardContext.Provider>
  )
}

export function useWizard(): WizardContextValue {
  const ctx = useContext(WizardContext)
  if (!ctx) {
    throw new Error('useWizard must be used within a WizardProvider')
  }
  return ctx
}

export function configSaveError(error: unknown) {
  if (error instanceof HttpError && error.status === 409)
    return { conflict: true, message: 'Settings changed elsewhere. Your draft was not saved.' }
  if (error instanceof HttpError && error.status === 422)
    return { conflict: false, message: 'Invalid settings. Check the selected modules and limits.' }
  return { conflict: false, message: 'Could not save assessment settings. Your draft is retained.' }
}
