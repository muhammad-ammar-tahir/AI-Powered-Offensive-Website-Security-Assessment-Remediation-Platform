import { describe, expect, it } from 'vitest'

import {
  AssessmentConfigFormSchema,
  LoginFormSchema,
  ProjectFormSchema,
  ScopeFormSchema,
} from './zod-schemas'

describe('zod-schemas', () => {
  it('validates LoginFormSchema', () => {
    expect(
      LoginFormSchema.safeParse({
        email: 'head@aegis.internal',
        password: 'password123',
        rememberDevice: true,
      }).success,
    ).toBe(true)

    expect(
      LoginFormSchema.safeParse({
        email: 'not-an-email',
        password: 'short',
        rememberDevice: false,
      }).success,
    ).toBe(false)
  })

  it('validates ProjectFormSchema', () => {
    expect(
      ProjectFormSchema.safeParse({
        name: 'Core Auth Gateway',
        url: 'https://auth.example.internal',
        owner: 'Identity Team',
        environment: 'production',
      }).success,
    ).toBe(true)

    expect(
      ProjectFormSchema.safeParse({
        name: 'ab',
        url: 'ftp://invalid-protocol.local',
        owner: '',
        environment: 'production',
      }).success,
    ).toBe(false)
  })

  it('validates ScopeFormSchema with optional paths', () => {
    expect(
      ScopeFormSchema.safeParse({
        domains: ['api.example.internal'],
        cidrs: ['10.24.0.0/24'],
        ports: [443, 8443],
        paths: [],
      }).success,
    ).toBe(true)

    expect(
      ScopeFormSchema.safeParse({
        domains: [],
        cidrs: ['not-a-cidr'],
        ports: [],
        paths: ['missing-leading-slash'],
      }).success,
    ).toBe(false)
  })

  it('validates AssessmentConfigFormSchema', () => {
    expect(
      AssessmentConfigFormSchema.safeParse({
        depth: 'blackbox',
        profile: 'passive',
        modules: ['httpx', 'nuclei'],
        maxConcurrency: 4,
        maxDurationMinutes: 60,
        requestsPerSecond: 20,
      }).success,
    ).toBe(true)

    expect(
      AssessmentConfigFormSchema.safeParse({
        depth: 'deep',
        profile: 'active',
        modules: [],
        maxConcurrency: 0,
        maxDurationMinutes: 2,
        requestsPerSecond: 500,
      }).success,
    ).toBe(false)
  })
})
