import { NavLink, Outlet } from 'react-router'

import { useAuth } from '../features/auth/AuthContext'
import { OrgSwitcher } from '../features/organizations/OrgSwitcher'

const navLink = ({ isActive }: { isActive: boolean }) =>
  isActive ? 'font-medium text-slate-900' : 'text-slate-500 hover:text-slate-900'

/** Page frame shared by every route: header with navigation, then the active page. */
export function Layout() {
  const { status, user, logout } = useAuth()
  const signedIn = status === 'signed-in'
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-4 px-6 py-3 text-sm">
          <span className="text-base font-semibold">RAG Engine</span>
          {signedIn && <OrgSwitcher />}
          <nav className="flex grow gap-4">
            {signedIn && (
              <NavLink to="/organizations" end className={navLink}>
                Organizations
              </NavLink>
            )}
            <NavLink to="/status" className={navLink}>
              Status
            </NavLink>
          </nav>
          {signedIn && (
            <>
              <span className="text-slate-500">{user?.email}</span>
              <button
                type="button"
                className="text-slate-700 hover:underline"
                onClick={() => {
                  logout().catch(() => window.alert('Could not sign out. Please try again.'))
                }}
              >
                Sign out
              </button>
            </>
          )}
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-6 py-10">
        <Outlet />
      </main>
    </div>
  )
}
