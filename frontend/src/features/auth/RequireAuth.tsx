import { Navigate, Outlet, useLocation } from 'react-router'

import { MainButton, Problem } from '../../components/fields'
import { Loading } from '../../components/Loading'
import { Page } from '../frame/Page'
import { useAuth } from './AuthContext'

/**
 * Shows the nested routes to signed-in users only. This is for convenience, not security: the
 * API checks every request itself, whatever the browser displays.
 */
export function RequireAuth() {
  const { status, hasSignedOut, retry } = useAuth()
  const location = useLocation()

  if (status === 'loading') {
    return (
      <Page>
        <Loading />
      </Page>
    )
  }
  if (status === 'error') {
    return (
      <Page title="No connection">
        <div className="max-w-107 space-y-4">
          <Problem>The server cannot be reached.</Problem>
          <MainButton onClick={retry}>Try again</MainButton>
        </div>
      </Page>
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
