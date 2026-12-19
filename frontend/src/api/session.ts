import type { components } from './schema'

export type Session = components['schemas']['SessionResponse']
export type User = components['schemas']['UserResponse']

/**
 * The access token lives only in this variable: never in localStorage, where any script injected
 * into the page could read it. A page reload loses it, and the httpOnly refresh cookie (which
 * JavaScript cannot read) is then exchanged for a new one.
 */
let accessToken: string | null = null
let onSessionLost: () => void = () => {}
let refreshInFlight: Promise<Session | null> | null = null

export const baseUrl: string = import.meta.env.VITE_API_BASE_URL ?? ''

export function setAccessToken(token: string | null) {
  accessToken = token
}

/** Called when a refresh fails while signed in, so the UI can return to the sign-in page. */
export function setSessionLostHandler(handler: () => void) {
  onSessionLost = handler
}

async function requestRefresh(): Promise<Session | null> {
  const response = await fetch(`${baseUrl}/api/v1/auth/refresh`, {
    method: 'POST',
    credentials: 'include',
  })
  if (response.ok) {
    const session = (await response.json()) as Session
    setAccessToken(session.access_token)
    return session
  }
  if (response.status === 401) return null
  // A server error does not mean the user is signed out, so don't treat it that way.
  throw new Error(`Could not restore your session (HTTP ${response.status}).`)
}

/** Get a new access token. Simultaneous callers share one request, because each cookie works once. */
export function refreshSession(): Promise<Session | null> {
  refreshInFlight ??= requestRefresh().finally(() => {
    refreshInFlight = null
  })
  return refreshInFlight
}

/** fetch() that adds the access token and, if it has expired, refreshes it and retries once. */
export async function authFetch(request: Request): Promise<Response> {
  if (!accessToken) return fetch(request)
  const retry = request.clone() // a request body can only be read once
  request.headers.set('Authorization', `Bearer ${accessToken}`)
  const response = await fetch(request)
  if (response.status !== 401) return response

  if (!(await refreshSession())) {
    setAccessToken(null)
    onSessionLost()
    return response
  }
  retry.headers.set('Authorization', `Bearer ${accessToken}`)
  return fetch(retry)
}
