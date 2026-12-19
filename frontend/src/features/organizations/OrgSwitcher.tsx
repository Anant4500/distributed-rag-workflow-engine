import { useNavigate, useParams } from 'react-router'

import { Select } from '../../components/ui'
import { useOrganizations } from './queries'

/** The URL holds the current organization, so links, reloads and browser tabs all just work. */
export function OrgSwitcher() {
  const { organizationId = '' } = useParams()
  const navigate = useNavigate()
  const { data: organizations } = useOrganizations()
  if (!organizations?.length) return null

  const known = organizations.some((organization) => organization.id === organizationId)
  return (
    <Select
      aria-label="Organization"
      value={known ? organizationId : ''}
      onChange={(event) => void navigate(`/organizations/${event.target.value}`)}
    >
      <option value="" disabled>
        Choose organization
      </option>
      {organizations.map((organization) => (
        <option key={organization.id} value={organization.id}>
          {organization.name}
        </option>
      ))}
    </Select>
  )
}
