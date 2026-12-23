import { Navigate, Outlet, useLocation } from 'react-router'

import { Button, ErrorNote } from '../../components/ui'
import { useAuth } from './AuthContext'

/**
 * Shows the nested routes to signed-in users only. This is for convenience, not security: the
 * API checks every request itself, whatever the browser displays.
 */
export function RequireAuth() {
  const { status, hasSignedOut, retry } = useAuth()
  const location = useLocation()

  if (status === 'loading') return <p className="text-sm text-slate-500">Loading…</p>
  if (status === 'error') {
    return (
      <div className="space-y-3">
        <ErrorNote>Can't reach the server.</ErrorNote>
        <Button onClick={retry}>Try again</Button>
      </div>
    )
  }
  if (status === 'signed-out') {
    // Come back to this page after signing in, but not after signing out on purpose: the next person at
    // this browser may be somebody else.
    return (
      <Navigate to="/login" replace state={hasSignedOut ? null : { from: location.pathname }} />
    )
  }
  return <Outlet />
}
