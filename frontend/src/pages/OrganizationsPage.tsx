import { type ReactNode, useState } from 'react'

import { buttonLook } from '../components/buttonLook'
import { Columns, SidePanel } from '../components/Columns'
import { Problem } from '../components/fields'
import { Icon } from '../components/Icon'
import { Loading } from '../components/Loading'
import { Sheet } from '../components/Modal'
import { useIsWide } from '../components/useIsWide'
import { useAuth } from '../features/auth/AuthContext'
import { ConfirmNotice } from '../features/auth/ConfirmNotice'
import { Page } from '../features/frame/Page'
import { PART } from '../features/organizations/headings'
import { type MyRequest, useMyRequests } from '../features/organizations/joining'
import { CreateForm, JoinForm } from '../features/organizations/JoinOrCreate'
import { RequestList, WaitingCard } from '../features/organizations/MyRequests'
import { OrganizationCard } from '../features/organizations/OrganizationCard'
import { type Organization, useOrganizations } from '../features/organizations/queries'

const JOIN_NOTE = 'You get the ID from the organization. An owner or admin then accepts or rejects you.'
const CREATE_NOTE = 'You become its owner. It gets its own ID and its own color.'

export function OrganizationsPage() {
  const { data: requests = [], isPending } = useMyRequests()
  const isWaiting = requests.some((request) => request.status === 'waiting')
  // While somebody waits, the organization can appear here at any moment.
  const { data: organizations, error } = useOrganizations(isWaiting ? 15_000 : false)

  if (organizations?.length) {
    return <YourOrganizations organizations={organizations} requests={requests} />
  }
  if (!organizations || isPending) {
    return (
      <Page title="Your organizations" phoneTitle="Organizations">
        {error ? (
          <Problem>{error.message}</Problem>
        ) : (
          <Loading />
        )}
      </Page>
    )
  }
  return <Welcome requests={requests} />
}

function YourOrganizations({
  organizations,
  requests,
}: {
  organizations: Organization[]
  requests: MyRequest[]
}) {
  const isWide = useIsWide()
  const mustConfirm = useAuth().user?.must_confirm_email // the server refuses both until then
  const [open, setOpen] = useState<'join' | 'create' | null>(null) // on a smaller screen
  const note = (text: string) => (
    <p className="mt-3 text-[0.84rem] leading-normal text-pretty text-quiet">{text}</p>
  )
  const join = (
    <>
      <JoinForm />
      {note(JOIN_NOTE)}
    </>
  )
  const create = (
    <>
      <CreateForm hasLabel look={isWide ? 'light' : 'main'} />
      {note(CREATE_NOTE)}
    </>
  )
  return (
    <Page title="Your organizations" phoneTitle="Organizations">
      <Columns
        side={
          isWide && (
            <SidePanel label="Another organization">
              {mustConfirm ? (
                <ConfirmNotice />
              ) : (
                <>
                  <section>
                    <h2 className={`mb-3.5 ${PART}`}>Join an organization</h2>
                    {join}
                  </section>
                  <section className="mt-6.5 border-t border-brand/20 pt-6">
                    <h2 className={`mb-3.5 ${PART}`}>Create a new one</h2>
                    {create}
                  </section>
                </>
              )}
            </SidePanel>
          )
        }
      >
        <ul aria-label="Your organizations" className="grid gap-3 md:grid-cols-2 md:gap-4">
          {organizations.map((organization) => (
            <li key={organization.id} className="grid min-w-0">
              <OrganizationCard organization={organization} />
            </li>
          ))}
        </ul>
        {!isWide && mustConfirm && (
          <div className="mt-4.5 md:max-w-120">
            <ConfirmNotice />
          </div>
        )}
        {!isWide && !mustConfirm && (
          <div className="mt-4.5 grid grid-cols-2 gap-2.5 md:max-w-120">
            <button type="button" onClick={() => setOpen('join')} className={buttonLook('main')}>
              Join another
            </button>
            <button type="button" onClick={() => setOpen('create')} className={buttonLook('light')}>
              Create one
            </button>
          </div>
        )}
        <div className="mt-8.5 empty:hidden">
          {requests.length > 0 && <RequestList requests={requests} />}
        </div>
      </Columns>
      {!isWide && open === 'join' && (
        <Sheet title="Join an organization" onClose={() => setOpen(null)}>
          {join}
        </Sheet>
      )}
      {!isWide && open === 'create' && (
        <Sheet title="Create an organization" onClose={() => setOpen(null)}>
          {create}
        </Sheet>
      )}
    </Page>
  )
}

/** For people who are in no organization yet. */
function Welcome({ requests }: { requests: MyRequest[] }) {
  const { user } = useAuth()
  const waiting = requests.filter((request) => request.status === 'waiting')
  const rejected = requests.filter((request) => request.status !== 'waiting')
  const isWaiting = waiting.length > 0
  return (
    <Page phoneTitle="Organizations">
      <div
        className={`mx-auto max-w-190 lg:pb-8 ${isWaiting ? 'lg:pt-[12dvh]' : 'lg:pt-[min(28dvh,16rem)]'}`}
      >
        <h1 className="font-display text-[1.875rem] leading-[1.12] font-bold tracking-[-0.02em] wrap-anywhere lg:text-[2.625rem]">
          Welcome{user?.name && `, ${user.name}`}
        </h1>
        <p className="mt-1.5 mb-5 text-[0.94rem] text-pretty text-quiet lg:mt-2.25 lg:mb-7.5 lg:text-[1.06rem]">
          {isWaiting
            ? 'Somebody has to accept you first.'
            : user?.must_confirm_email
              ? 'One step is left before you can start.'
              : 'You are not in an organization yet. Join the one you work for, or create your own.'}
        </p>
        {isWaiting && (
          <div className="mb-8 space-y-4">
            {waiting.map((request) => (
              <WaitingCard key={request.id} request={request} />
            ))}
          </div>
        )}
        <ConfirmNotice isLarge />
        {!user?.must_confirm_email && (
          <div className="grid gap-3.5 md:grid-cols-2 md:gap-4.5">
            <Choice
              icon="members"
              title={isWaiting ? 'Join another one' : 'Join an organization'}
              text="Enter the ID that you got from it. An owner or admin then decides."
              isDark
            >
              <JoinForm isDark />
            </Choice>
            <Choice
              icon="organizations"
              title="Create an organization"
              text="You become its owner. You can add documents and invite people right away."
            >
              <CreateForm hasLabel={false} look="main" />
            </Choice>
          </div>
        )}
        <p className="mt-5.5 flex gap-3 text-[0.92rem] text-pretty text-quiet">
          <Icon name="mail" className="mt-px size-5 shrink-0 text-brand" />
          <span>
            <strong>Did you get an invitation link?</strong> Open it instead. Then nobody has to
            approve you.
          </span>
        </p>
        {rejected.length > 0 && (
          <div className="mt-8.5">
            <RequestList requests={rejected} />
          </div>
        )}
      </div>
    </Page>
  )
}

function Choice({
  icon,
  title,
  text,
  isDark = false,
  children,
}: {
  icon: 'members' | 'organizations'
  title: string
  text: string
  isDark?: boolean
  children: ReactNode
}) {
  return (
    <section
      data-panel
      data-dark={isDark || undefined}
      className={`flex flex-col rounded-[1.375rem] px-4.5 pt-4.75 pb-5 md:px-6 md:pt-6 md:pb-6.5 ${isDark ? 'bg-brand text-white' : 'bg-brand-tint'}`}
    >
      <Icon name={icon} className={`mb-3 size-7.5 max-md:hidden ${isDark ? '' : 'text-brand'}`} />
      <h2 className="font-display text-xl leading-tight font-bold md:text-[1.375rem]">{title}</h2>
      <p
        className={`mt-1 mb-4 grow text-[0.92rem] text-pretty ${isDark ? 'text-white/90' : 'text-quiet'}`}
      >
        {text}
      </p>
      {children}
    </section>
  )
}
