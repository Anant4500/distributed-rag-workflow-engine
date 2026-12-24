import { createContext, useContext } from 'react'

import type { Schema } from '../../api/client'
import type { User } from '../../api/session'

export type Credentials = Schema<'LoginRequest'>
export type Registration = Schema<'RegisterRequest'>

export interface Auth {
  /** `loading` while checking for an existing session; `error` if the API could not be reached. */
  status: 'loading' | 'signed-out' | 'signed-in' | 'error'
  user: User | null
  /** After signing out on purpose, but not after an expired session. */
  hasSignedOut: boolean
  login: (credentials: Credentials) => Promise<void>
  register: (registration: Registration) => Promise<void>
  /** Creates the account of an invited person, who is then signed in and a member. */
  joinWithInvitation: (registration: Schema<'InvitationRegister'>) => Promise<void>
  /** Signs out all other browsers, but not this one. */
  changePassword: (change: Schema<'PasswordChange'>) => Promise<void>
  updateName: (name: string) => Promise<void>
  /** With the secret of the link from the email. */
  confirmEmail: (secret: string) => Promise<void>
  /** Look whether something has changed, for example in another tab. */
  reloadUser: () => Promise<void>
  logout: () => Promise<void>
  retry: () => void
}

export const AuthContext = createContext<Auth | null>(null)

export function useAuth(): Auth {
  const auth = useContext(AuthContext)
  if (!auth) throw new Error('useAuth must be used inside <AuthProvider>')
  return auth
}
