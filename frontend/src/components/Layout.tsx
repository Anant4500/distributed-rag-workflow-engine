import { Link, NavLink, Outlet } from 'react-router'

import { APP_NAME } from '../brand'
import { useAuth } from '../features/auth/AuthContext'
import { OrgSwitcher } from '../features/organizations/OrgSwitcher'
import { useFillsScreen } from './useFillsScreen'

const navLink = ({ isActive }: { isActive: boolean }) =>
  isActive ? 'font-medium text-slate-900' : 'text-slate-500 hover:text-slate-900'

/** Page frame shared by every route: header with navigation, then the active page. */
export function Layout() {
  const { status, user, logout } = useAuth()
  const signedIn = status === 'signed-in'
  const fillsScreen = useFillsScreen()
  return (
    <div
      className={`min-h-dvh text-slate-900 ${fillsScreen ? 'md:flex md:h-dvh md:flex-col' : ''}`}
    >
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-4 px-6 py-3 text-sm">
          <span className="text-base font-semibold">{APP_NAME}</span>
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
              <Link to="/account" title="Your account" className="text-slate-500 hover:text-slate-900">
                {user?.name ?? user?.email}
              </Link>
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
      <main
        className={`mx-auto w-full max-w-5xl px-6 ${fillsScreen ? 'py-6 md:flex md:min-h-0 md:grow md:flex-col' : 'py-10'}`}
      >
        <Outlet />
      </main>
    </div>
  )
}
