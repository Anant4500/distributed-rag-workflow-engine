import { Navigate } from 'react-router'

import { ErrorNote } from '../components/ui'
import { useOrganizations } from '../features/organizations/queries'

/** Where people arrive after signing in: directly in their organization, if they have just one. */
export function HomePage() {
  const { data: organizations, error } = useOrganizations()
  if (error) return <ErrorNote>{error.message}</ErrorNote>
  if (!organizations) return <p className="text-sm text-slate-500">Loading…</p>
  const only = organizations.length === 1 ? organizations[0] : null
  return <Navigate to={only ? `/organizations/${only.id}` : '/organizations'} replace />
}
