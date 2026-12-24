import createClient from 'openapi-fetch'

import type { components, paths } from './schema'
import { authFetch, baseUrl } from './session'

/**
 * Typed API client. `paths` is generated from the backend's OpenAPI schema (`npm run gen:api`),
 * so a wrong URL, method or field name is a TypeScript error instead of a runtime bug.
 *
 * Empty base URL = same origin: the Vite proxy in development, and the same domain behind a
 * reverse proxy in production. Set VITE_API_BASE_URL only if the API lives on another origin.
 */
export const api = createClient<paths>({ baseUrl, credentials: 'include', fetch: authFetch })

/** Shorthand for a response/request model defined by the backend. */
export type Schema<Name extends keyof components['schemas']> = components['schemas'][Name]

/** Turn any API error body into a sentence for the user. */
export function errorMessage(error: unknown): string {
  if (typeof error === 'object' && error !== null && 'detail' in error) {
    const { detail } = error
    if (typeof detail === 'string') return detail
    // FastAPI validation errors: a list of { loc, msg }.
    if (Array.isArray(detail) && typeof detail[0]?.msg === 'string') return detail[0].msg
  }
  return 'Something went wrong. Please try again.'
}

/** What the server answered. `code` says which problem it was, such as "invitation_locked". */
export class ApiError extends Error {
  readonly code: string

  constructor(body: unknown) {
    super(errorMessage(body))
    const hasCode = typeof body === 'object' && body !== null && 'code' in body
    this.code = hasCode ? String(body.code) : ''
  }
}

/** Return the data of a successful call, or throw an Error with a readable message. */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (!result.response.ok) throw new ApiError(result.error)
  return result.data as T
}
