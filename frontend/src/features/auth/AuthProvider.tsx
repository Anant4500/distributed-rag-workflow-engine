import { useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useCallback, useEffect, useMemo, useState } from 'react'

import { api, unwrap } from '../../api/client'
import {
  refreshSession,
  type Session,
  setAccessToken,
  setSessionLostHandler,
  type User,
} from '../../api/session'
import { type Auth, AuthContext, type Credentials, type Registration } from './AuthContext'
import { rememberSignedIn } from './signedInBefore'

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [status, setStatus] = useState<Auth['status']>('loading')
  const [user, setUser] = useState<User | null>(null)
  const [hasSignedOut, setHasSignedOut] = useState(false)

  const applySession = useCallback(
    (session: Session | null) => {
      // Drop cached data so the next user of this browser never sees the previous one's.
      queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== 'system' })
      setAccessToken(session?.access_token ?? null)
      setUser(session?.user ?? null)
      setStatus(session ? 'signed-in' : 'signed-out')
      setHasSignedOut(false)
      rememberSignedIn(session !== null)
    },
    [queryClient],
  )

  // After a page load there is no access token yet: ask for one using the refresh cookie.
  const restore = useCallback(() => {
    refreshSession().then(applySession, () => setStatus('error'))
  }, [applySession])

  useEffect(() => {
    setSessionLostHandler(() => applySession(null))
    restore()
  }, [applySession, restore])

  const auth = useMemo<Auth>(
    () => ({
      status,
      user,
      hasSignedOut,
      login: async (body: Credentials) =>
        applySession(unwrap(await api.POST('/api/v1/auth/login', { body }))),
      register: async (body: Registration) =>
        applySession(unwrap(await api.POST('/api/v1/auth/register', { body }))),
      joinWithInvitation: async (body) =>
        applySession(unwrap(await api.POST('/api/v1/invitations/register', { body }))),
      changePassword: async (body) => {
        // The same person as before, so nothing that is on the screen has to be loaded again.
        const session = unwrap(await api.POST('/api/v1/auth/password', { body }))
        setAccessToken(session.access_token)
      },
      updateName: async (name) => {
        setUser(unwrap(await api.PATCH('/api/v1/users/me', { body: { name } })))
        await queryClient.invalidateQueries({ queryKey: ['organizations'] }) // lists of members
      },
      confirmEmail: async (secret) =>
        setUser(unwrap(await api.POST('/api/v1/auth/email/confirm', { body: { secret } }))),
      reloadUser: async () => setUser(unwrap(await api.GET('/api/v1/users/me'))),
      logout: async () => {
        unwrap(await api.POST('/api/v1/auth/logout'))
        applySession(null)
        setHasSignedOut(true)
      },
      retry: () => {
        setStatus('loading')
        restore()
      },
    }),
    [status, user, hasSignedOut, applySession, restore, queryClient],
  )

  return <AuthContext value={auth}>{children}</AuthContext>
}
