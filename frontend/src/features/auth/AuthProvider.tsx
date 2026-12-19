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
import { type Auth, AuthContext, type Credentials } from './AuthContext'

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [status, setStatus] = useState<Auth['status']>('loading')
  const [user, setUser] = useState<User | null>(null)

  const applySession = useCallback(
    (session: Session | null) => {
      // Drop cached data so the next user of this browser never sees the previous one's.
      queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== 'system' })
      setAccessToken(session?.access_token ?? null)
      setUser(session?.user ?? null)
      setStatus(session ? 'signed-in' : 'signed-out')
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
      login: async (body: Credentials) =>
        applySession(unwrap(await api.POST('/api/v1/auth/login', { body }))),
      register: async (body: Credentials) =>
        applySession(unwrap(await api.POST('/api/v1/auth/register', { body }))),
      logout: async () => {
        unwrap(await api.POST('/api/v1/auth/logout'))
        applySession(null)
      },
      retry: () => {
        setStatus('loading')
        restore()
      },
    }),
    [status, user, applySession, restore],
  )

  return <AuthContext value={auth}>{children}</AuthContext>
}
