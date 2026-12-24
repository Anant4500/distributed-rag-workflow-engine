import { Navigate } from 'react-router'

import { Problem } from '../components/fields'
import { useOrganizations } from '../features/organizations/queries'

/** Where people arrive after signing in: directly in their organization, if they have just one. */
export function HomePage() {
  const { data: organizations, error } = useOrganizations()
  if (error) {
    return (
      <main className="mx-auto max-w-160 p-6">
        <Problem>{error.message}</Problem>
      </main>
    )
  }
  if (!organizations) return <p className="appears-late p-6 text-quiet">Loading…</p>
  const only = organizations.length === 1 ? organizations[0] : null
  return <Navigate to={only ? `/organizations/${only.id}` : '/organizations'} replace />
}
