import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'

import type {
  AssessmentConfigFormValues,
  ProjectFormValues,
  ScopeFormValues,
} from '@/lib/zod-schemas'
import type { DnsValidationResult, ScopeValidationResult } from '@/services/projects.service'

const WIZARD_STORAGE_KEY = 'aegis_register_project_wizard_v1'

export type WizardStepSlug = 'details' | 'scope' | 'config' | 'review'

export interface WizardState {
  projectId: string | null
  details: ProjectFormValues
  scope: ScopeFormValues
  config: AssessmentConfigFormValues
  impactAcknowledged: boolean
  dnsValidation: DnsValidationResult | null
  scopeValidation: ScopeValidationResult | null
}

const DEFAULT_STATE: WizardState = {
  projectId: null,
  details: {
    name: '',
    url: '',
    owner: 'Identity Platform Team',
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
    maxConcurrency: 4,
    maxDurationMinutes: 60,
    requestsPerSecond: 20,
  },
  impactAcknowledged: false,
  dnsValidation: null,
  scopeValidation: null,
}

function loadInitialState(): WizardState {
  if (typeof window === 'undefined') return DEFAULT_STATE
  try {
    const raw = window.sessionStorage.getItem(WIZARD_STORAGE_KEY)
    if (!raw) return DEFAULT_STATE
    const parsed = JSON.parse(raw) as Partial<WizardState>
    return {
      ...DEFAULT_STATE,
      ...parsed,
      details: { ...DEFAULT_STATE.details, ...parsed.details },
      scope: { ...DEFAULT_STATE.scope, ...parsed.scope },
      config: { ...DEFAULT_STATE.config, ...parsed.config },
    }
  } catch {
    return DEFAULT_STATE
  }
}

interface WizardContextValue {
  state: WizardState
  setProjectId: (projectId: string) => void
  setDetails: (details: ProjectFormValues) => void
  setScope: (scope: ScopeFormValues) => void
  setConfig: (config: AssessmentConfigFormValues) => void
  setImpactAcknowledged: (acknowledged: boolean) => void
  setDnsValidation: (result: DnsValidationResult | null) => void
  setScopeValidation: (result: ScopeValidationResult | null) => void
  resetWizard: () => void
}

const WizardContext = createContext<WizardContextValue | null>(null)

export function WizardProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<WizardState>(loadInitialState)

  useEffect(() => {
    try {
      window.sessionStorage.setItem(WIZARD_STORAGE_KEY, JSON.stringify(state))
    } catch {
      // Ignore storage quota errors
    }
  }, [state])

  const setProjectId = useCallback((projectId: string) => {
    setState((prev) => ({ ...prev, projectId }))
  }, [])

  const setDetails = useCallback((details: ProjectFormValues) => {
    setState((prev) => ({ ...prev, details }))
  }, [])

  const setScope = useCallback((scope: ScopeFormValues) => {
    setState((prev) => ({ ...prev, scope }))
  }, [])

  const setConfig = useCallback((config: AssessmentConfigFormValues) => {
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

  const resetWizard = useCallback(() => {
    setState(DEFAULT_STATE)
    window.sessionStorage.removeItem(WIZARD_STORAGE_KEY)
  }, [])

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
        resetWizard,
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
