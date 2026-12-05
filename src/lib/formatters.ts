import { format, formatDistanceToNow, isValid, parseISO } from 'date-fns'

export type SeverityLevel = 'critical' | 'high' | 'medium' | 'low' | 'info'

const SEVERITY_RANK: Record<SeverityLevel, number> = {
  critical: 0,
  high: 1,
  medium: 2,
  low: 3,
  info: 4,
}

function toDate(value: string | Date | number | null | undefined): Date | null {
  if (value === null || value === undefined || value === '') return null
  const d = typeof value === 'string' ? parseISO(value) : new Date(value)
  return isValid(d) ? d : null
}

export function formatDate(
  value: string | Date | number | null | undefined,
  pattern = 'yyyy-MM-dd HH:mm',
): string {
  const d = toDate(value)
  if (!d) return '—'
  return format(d, pattern)
}

export function formatRelativeTime(
  value: string | Date | number | null | undefined,
): string {
  const d = toDate(value)
  if (!d) return '—'
  return formatDistanceToNow(d, { addSuffix: true })
}

export function getSeverityRank(severity: SeverityLevel): number {
  return SEVERITY_RANK[severity] ?? 99
}

export function compareSeverity(a: SeverityLevel, b: SeverityLevel): number {
  return getSeverityRank(a) - getSeverityRank(b)
}

