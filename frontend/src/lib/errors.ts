export class HttpError extends Error {
  public readonly status: number
  refreshFailed = false

  constructor(status: number, message: string) {
    super(message)
    this.name = 'HttpError'
    this.status = status
  }
}

export class NotFoundError extends HttpError {
  constructor(message = 'Resource not found') {
    super(404, message)
    this.name = 'NotFoundError'
  }
}

export class UnauthorizedError extends HttpError {
  constructor(message = 'Authentication required') {
    super(401, message)
    this.name = 'UnauthorizedError'
  }
}

export class ForbiddenError extends HttpError {
  constructor(message = 'Insufficient permissions') {
    super(403, message)
    this.name = 'ForbiddenError'
  }
}

export class ValidationError extends HttpError {
  public readonly fields: Record<string, string[]>

  constructor(message = 'Validation failed', fields: Record<string, string[]> = {}) {
    super(422, message)
    this.name = 'ValidationError'
    this.fields = fields
  }
}

export class ServerError extends HttpError {
  constructor(status = 500, message = 'Internal server error') {
    super(status, message)
    this.name = 'ServerError'
  }
}

export class NotImplementedError extends HttpError {
  constructor(message = 'Not implemented') {
    super(501, message)
    this.name = 'NotImplementedError'
  }
}

export function requireResponse(condition: unknown): asserts condition {
  if (!condition) throw new ServerError(502, 'Invalid response from server')
}

export function mapHttpError(status: number, data?: unknown, fallbackMessage?: string): HttpError {
  const payload = (data && typeof data === 'object' ? data : {}) as {
    message?: string
    detail?: unknown
    fields?: Record<string, string[]>
  }
  const msg =
    (typeof payload.message === 'string' && payload.message) ||
    (typeof payload.detail === 'string' && payload.detail) ||
    fallbackMessage

  if (
    status === 422 &&
    payload.detail &&
    typeof payload.detail === 'object' &&
    'message' in payload.detail &&
    typeof payload.detail.message === 'string'
  ) {
    const errors =
      'errors' in payload.detail && Array.isArray(payload.detail.errors)
        ? payload.detail.errors.filter((item): item is string => typeof item === 'string')
        : []
    return new ValidationError(payload.detail.message, { _root: errors })
  }
  if (status === 422 && Array.isArray(payload.detail)) {
    const fields: Record<string, string[]> = Object.create(null)
    const messages: string[] = []
    for (const issue of payload.detail) {
      if (!issue || typeof issue.msg !== 'string' || !Array.isArray(issue.loc)) continue
      const loc = issue.loc.filter(
        (part: unknown) => typeof part === 'string' || typeof part === 'number',
      )
      const path = ['body', 'path', 'query', 'header', 'cookie'].includes(loc[0])
        ? loc.slice(1)
        : loc
      const field = path.join('.') || '_root'
      fields[field] ??= []
      fields[field].push(issue.msg)
      messages.push(issue.msg)
    }
    return new ValidationError(messages.join('; ') || 'Validation failed', fields)
  }

  if (status === 401) return new UnauthorizedError(msg)
  if (status === 403) return new ForbiddenError(msg)
  if (status === 404) return new NotFoundError(msg)
  if (status === 400 || status === 422) return new ValidationError(msg, payload.fields ?? {})
  if (status >= 500) return new ServerError(status, msg)
  return new HttpError(status, msg || `Request failed (${status})`)
}

export function getErrorMessage(error: unknown): string {
  if (error instanceof Error && error.message) return error.message
  return 'An unexpected error occurred'
}
