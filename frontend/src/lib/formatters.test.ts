import { describe, expect, it } from 'vitest'

import { compareSeverity, formatDate, formatRelativeTime, getSeverityRank } from './formatters'

describe('formatters', () => {
  it('formats valid ISO timestamps and returns em-dash for invalid inputs', () => {
    expect(formatDate('2026-12-05T10:15:00Z', 'yyyy-MM-dd')).toBe('2026-12-05')
    expect(formatDate(null)).toBe('—')
    expect(formatDate('')).toBe('—')
    expect(formatDate('not-a-date')).toBe('—')
  })

  it('formats relative time and returns em-dash for empty dates', () => {
    const recent = new Date(Date.now() - 60_000).toISOString()
    expect(formatRelativeTime(recent)).toContain('ago')
    expect(formatRelativeTime(undefined)).toBe('—')
  })

  it('orders severities from critical to info', () => {
    expect(getSeverityRank('critical')).toBeLessThan(getSeverityRank('high'))
    expect(getSeverityRank('high')).toBeLessThan(getSeverityRank('medium'))
    expect(getSeverityRank('medium')).toBeLessThan(getSeverityRank('low'))
    expect(getSeverityRank('low')).toBeLessThan(getSeverityRank('info'))

    const unsorted = ['info', 'low', 'critical', 'medium', 'high'] as const
    expect([...unsorted].sort(compareSeverity)).toEqual([
      'critical',
      'high',
      'medium',
      'low',
      'info',
    ])
  })
})
