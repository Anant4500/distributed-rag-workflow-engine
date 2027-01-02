import { Outlet, useParams } from 'react-router'

import { Problem } from '../../components/fields'
import { Loading } from '../../components/Loading'
import { NotFoundPage } from '../../pages/NotFoundPage'
import { UploadsProvider } from '../documents/UploadsProvider'
import { Page } from '../frame/Page'
import { useOrganizations } from './queries'

/**
 * Shows the pages of an organization to its members. The server checks every request itself. This
 * only avoids a page full of errors.
 */
export function RequireOrganization() {
  const { organizationId = '' } = useParams()
  const { data: organizations, error, isFetching } = useOrganizations()
  if (organizations?.some((organization) => organization.id === organizationId)) {
    return (
      <UploadsProvider key={organizationId} organizationId={organizationId}>
        <Outlet />
      </UploadsProvider>
    )
  }
  // Somebody who has just joined may still have the old list.
  if (isFetching) {
    return (
      <Page>
        <Loading />
      </Page>
    )
  }
  if (error) {
    return (
      <Page title="Something went wrong">
        <Problem>{error.message}</Problem>
      </Page>
    )
  }
  return <NotFoundPage />
}
