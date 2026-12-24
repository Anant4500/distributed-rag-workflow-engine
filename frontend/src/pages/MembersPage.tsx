import { useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router'

import { Columns, SidePanel } from '../components/Columns'
import { Icon } from '../components/Icon'
import { useIsWide } from '../components/useIsWide'
import { ActionLink } from '../features/frame/actions'
import { Page } from '../features/frame/Page'
import { PART } from '../features/organizations/headings'
import { Invitations } from '../features/organizations/Invitations'
import { InviteForm, NewLinks } from '../features/organizations/InvitePeople'
import type { Invited } from '../features/organizations/joining'
import { People } from '../features/organizations/People'
import { type Organization, useOrganizations } from '../features/organizations/queries'
import { isAtLeast } from '../features/organizations/roles'
import {
  ColorChoice,
  JoiningSettings,
  RolesExplained,
} from '../features/organizations/Settings'
import { Waiting } from '../features/organizations/Waiting'

export function MembersPage() {
  const { organizationId } = useParams()
  const { data: organizations } = useOrganizations()
  const organization = organizations?.find(({ id }) => id === organizationId)
  if (!organization) return null // `RequireOrganization` has checked it
  // `key` resets what is typed or chosen when switching the organization.
  return <Members key={organizationId} organization={organization} />
}

/**
 * Who is in the organization, and who may join. Inviting people has an address of its own. A wide
 * screen shows it next to the list, and a smaller one instead of the list.
 */
function Members({ organization }: { organization: Organization }) {
  const { id, my_role } = organization
  const navigate = useNavigate()
  const isWide = useIsWide()
  const isManager = isAtLeast(my_role, 'admin') // the server refuses the others as well
  const isOwner = my_role === 'owner'
  const address = `/organizations/${id}/members`
  const isInviting = useLocation().pathname.endsWith('/invite') && isManager
  // Kept here, so that new links are still there after a look at the list.
  const [created, setCreated] = useState<Invited[]>([])

  const links = created.filter((invited) => invited.secret).length
  const sent = created.filter((invited) => invited.sent_by_email).length
  const count = links + sent
  const title = sent
    ? `${sent === 1 ? '1 person' : `${sent} people`} invited`
    : links
      ? `${links} new ${links === 1 ? 'link' : 'links'}`
      : 'Invite people'
  const invite = created.length ? (
    <NewLinks
      key={created.map(({ email, secret }) => secret ?? email).join()}
      organizationId={id}
      created={created}
      onDone={() => {
        setCreated([])
        void navigate(address)
      }}
    />
  ) : (
    <InviteForm organizationId={id} isOwner={isOwner} onCreated={setCreated} />
  )
  if (isInviting && !isWide) {
    return (
      <Page title="Invite people" backTo={address}>
        <div className="max-w-130">
          {count > 0 && (
            <h2 className="mb-3.5 font-display text-[1.44rem] leading-tight font-bold">{title}</h2>
          )}
          {invite}
        </div>
      </Page>
    )
  }

  return (
    <Page
      title="Members"
      actions={
        isManager &&
        !isInviting && (
          <ActionLink icon="invite" label="Invite people" isMain to={`${address}/invite`} />
        )
      }
    >
      <Columns
        side={
          isInviting ? (
            <SidePanel label={title}>
              <div className="mb-3 flex items-start justify-between gap-3">
                <h2 className={PART}>{title}</h2>
                <Link
                  to={address}
                  aria-label="Close"
                  className="-m-2.5 grid size-10 place-items-center rounded-xl hover:bg-brand/10 focus-visible:outline-2 focus-visible:outline-brand"
                >
                  <Icon name="close" />
                </Link>
              </div>
              {invite}
            </SidePanel>
          ) : (
            <div className="max-xl:mt-9">
              <SidePanel label="Settings">
                {/* A line between the parts. */}
                <div className="[&>*+*]:mt-6.5 [&>*+*]:border-t [&>*+*]:border-brand/20 [&>*+*]:pt-6">
                  {isManager && <JoiningSettings organizationId={id} isOwner={isOwner} />}
                  {isOwner && <ColorChoice organization={organization} />}
                  <RolesExplained />
                </div>
              </SidePanel>
            </div>
          )
        }
      >
        <div className="space-y-6">
          {isManager && <Waiting organizationId={id} />}
          <People organization={organization} />
          {isManager && (
            <Invitations
              organizationId={id}
              onNewLink={(link) => {
                setCreated([link])
                void navigate(`${address}/invite`)
              }}
              onCanceled={(email) =>
                setCreated(created.filter((invited) => invited.email !== email))
              }
            />
          )}
        </div>
      </Columns>
    </Page>
  )
}
