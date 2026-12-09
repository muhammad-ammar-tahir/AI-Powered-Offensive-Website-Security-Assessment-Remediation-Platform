import { Code2, Globe, Lock, Package, Radar, Webhook, type LucideIcon } from 'lucide-react'

export const SCANNER_MODULE_GROUPS: Array<{
  group: string
  icon: LucideIcon
  modules: Array<{ id: string; name: string }>
}> = [
  {
    group: 'Recon',
    icon: Radar,
    modules: [
      { id: 'nmap', name: 'Nmap' },
      { id: 'httpx', name: 'httpx' },
      { id: 'whatweb', name: 'WhatWeb' },
    ],
  },
  {
    group: 'Web',
    icon: Globe,
    modules: [
      { id: 'zap', name: 'ZAP' },
      { id: 'nuclei', name: 'Nuclei' },
    ],
  },
  {
    group: 'Source',
    icon: Code2,
    modules: [
      { id: 'semgrep', name: 'Semgrep' },
      { id: 'gitleaks', name: 'Gitleaks' },
      { id: 'bandit', name: 'Bandit' },
    ],
  },
  {
    group: 'Dependencies',
    icon: Package,
    modules: [
      { id: 'trivy', name: 'Trivy' },
      { id: 'dependency-check', name: 'Dependency-Check' },
    ],
  },
  {
    group: 'TLS/Config',
    icon: Lock,
    modules: [
      { id: 'testssl', name: 'testssl.sh' },
      { id: 'lynis', name: 'Lynis' },
    ],
  },
  {
    group: 'API',
    icon: Webhook,
    modules: [
      { id: 'zap-api', name: 'ZAP (API)' },
      { id: 'openapi-tests', name: 'OpenAPI tests' },
    ],
  },
]

export const SCANNER_MODULE_LABELS: Record<string, string> = Object.fromEntries(
  SCANNER_MODULE_GROUPS.flatMap((g) => g.modules.map((m) => [m.id, m.name])),
)
