import createClient from 'openapi-fetch'

import type { components, paths } from './schema'

/**
 * Typed API client. `paths` is generated from the backend's OpenAPI schema (`npm run gen:api`),
 * so a wrong URL, method or field name is a TypeScript error instead of a runtime bug.
 *
 * Empty base URL = same origin: the Vite proxy in development, and the same domain behind a
 * reverse proxy in production. Set VITE_API_BASE_URL only if the API lives on another origin.
 */
export const api = createClient<paths>({
  baseUrl: import.meta.env.VITE_API_BASE_URL ?? '',
})

/** Shorthand for a response/request model defined by the backend. */
export type Schema<Name extends keyof components['schemas']> = components['schemas'][Name]
