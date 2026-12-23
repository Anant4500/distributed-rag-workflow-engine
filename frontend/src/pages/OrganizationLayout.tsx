import { NavLink, Outlet, useParams } from 'react-router'

import { useFillsScreen } from '../components/useFillsScreen'
import { useOrganizations } from '../features/organizations/queries'

const tab = ({ isActive }: { isActive: boolean }) =>
  `border-b-2 pb-2 ${isActive ? 'border-slate-900 font-medium' : 'border-transparent text-slate-500 hover:text-slate-900'}`

/** Name, role and tabs shared by all pages of one organization. */
export function OrganizationLayout() {
  const { organizationId } = useParams()
  const { data: organizations } = useOrganizations()
  const organization = organizations?.find((item) => item.id === organizationId)
  const fillsScreen = useFillsScreen()
  return (
    <div className={`space-y-6 ${fillsScreen ? 'md:flex md:min-h-0 md:grow md:flex-col' : ''}`}>
      {organization && (
        <div>
          <h1 className="text-2xl font-semibold">{organization.name}</h1>
          <p className="mt-1 text-sm text-slate-600">Your role: {organization.my_role}</p>
          <nav aria-label="Organization" className="mt-4 flex flex-wrap gap-x-6 gap-y-2 border-b border-slate-200 text-sm">
            <NavLink to="documents" className={tab}>
              Documents
            </NavLink>
            <NavLink to="chat" className={tab}>
              Chat
            </NavLink>
            <NavLink to="workflows" className={tab}>
              Workflows
            </NavLink>
            <NavLink to="members" className={tab}>
              Members
            </NavLink>
            {/* Only hides the link; the server refuses members as well. */}
            {organization.my_role !== 'member' && (
              <NavLink to="analytics" className={tab}>
                Analytics
              </NavLink>
            )}
          </nav>
        </div>
      )}
      {/* For an unknown organization the page below shows the server's "not found" message. */}
      <Outlet />
    </div>
  )
}
