import { createContext, useContext } from 'react'

import type { Schema } from '../../api/client'
import type { User } from '../../api/session'

export type Credentials = Schema<'LoginRequest'>

export interface Auth {
  /** `loading` while checking for an existing session; `error` if the API could not be reached. */
  status: 'loading' | 'signed-out' | 'signed-in' | 'error'
  user: User | null
  login: (credentials: Credentials) => Promise<void>
  register: (credentials: Credentials) => Promise<void>
  logout: () => Promise<void>
  retry: () => void
}

export const AuthContext = createContext<Auth | null>(null)

export function useAuth(): Auth {
  const auth = useContext(AuthContext)
  if (!auth) throw new Error('useAuth must be used inside <AuthProvider>')
  return auth
}
