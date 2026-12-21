import { z } from 'zod'

export const LoginFormSchema = z.object({
  email: z
    .string()
    .trim()
    .regex(/^[^\s@]+@[^\s@]+$/, 'Enter a valid work email address'),
  password: z.string().min(8, 'Password must be at least 8 characters'),
  rememberDevice: z.boolean(),
})

export type LoginFormValues = z.infer<typeof LoginFormSchema>

export const ProjectFormSchema = z.object({
  name: z
    .string()
    .trim()
    .min(3, 'Project name must be at least 3 characters')
    .max(80, 'Project name must be under 80 characters'),
  url: z
    .string()
    .trim()
    .url('Enter a valid URL including protocol (https://...)')
    .refine((val) => val.startsWith('https://') || val.startsWith('http://'), {
      message: 'URL must start with http:// or https://',
    }),
  owner: z.string().trim().min(2, 'Owner name or team is required'),
  environment: z.enum(['production', 'staging', 'development']),
  description: z.string().trim().max(500, 'Description must be under 500 characters').optional(),
})

export type ProjectFormValues = z.infer<typeof ProjectFormSchema>

const CIDR_REGEX = /^(\d{1,3}\.){3}\d{1,3}\/([0-9]|[1-2][0-9]|3[0-2])$/
const DOMAIN_REGEX = /^(?:\*\.)?[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+$/

export const ScopeFormSchema = z.object({
  domains: z
    .array(z.string().trim().regex(DOMAIN_REGEX, 'Invalid domain pattern'))
    .min(1, 'At least one authorized domain is required'),
  cidrs: z.array(z.string().trim().regex(CIDR_REGEX, 'Invalid CIDR block (e.g. 10.0.0.0/24)')),
  ports: z
    .array(z.number().int().min(1, 'Port must be >= 1').max(65535, 'Port must be <= 65535'))
    .min(1, 'Select at least one authorized port'),
  paths: z.array(
    z
      .string()
      .trim()
      .refine((p) => p.startsWith('/'), { message: 'Paths must start with /' }),
  ),
})

export type ScopeFormValues = z.infer<typeof ScopeFormSchema>

export const AssessmentConfigSchema = z.object({
  depth: z.enum(['blackbox', 'deep']),
  profile: z.enum(['passive', 'active', 'custom']),
  modules: z.array(z.string().min(1)).min(1, 'Select at least one scanner module'),
  concurrency: z.number().int().min(1).max(20),
  durationSeconds: z.number().int().min(300).max(28800),
  rateLimit: z.number().int().min(1).max(200),
})

// Stored values may exceed the narrower wizard controls.
export const StoredConfigSchema = AssessmentConfigSchema.extend({
  concurrency: z.number().int().min(1).max(64),
  durationSeconds: z.number().int().min(60).max(86400),
  rateLimit: z.number().int().min(1).max(1000),
})

export type AssessmentConfigValues = z.infer<typeof AssessmentConfigSchema>

export const AssessmentConfigFormSchema = z.object({
  depth: z.enum(['blackbox', 'deep']),
  profile: z.enum(['passive', 'active', 'custom']),
  modules: z.array(z.string().min(1)).min(1, 'Select at least one scanner module'),
  maxConcurrency: z.number().int().min(1).max(20),
  maxDurationMinutes: z.number().int().min(5).max(480),
  requestsPerSecond: z.number().int().min(1).max(200),
})

export type AssessmentConfigFormValues = z.infer<typeof AssessmentConfigFormSchema>
