import { useMutation } from '@tanstack/react-query'
import { type ReactNode, useEffect, useRef } from 'react'
import { Link, NavLink } from 'react-router'

import { APP_NAME } from '../../brand'
import { Icon, type IconName } from '../../components/Icon'
import { initial } from '../../components/initial'
import { Logo } from '../../components/Logo'
import { useAuth } from '../auth/AuthContext'
import { providerInfo } from '../chat/providers'
import { useAIInfo } from '../chat/queries'
import { ROLE_TEXTS } from '../organizations/headings'
import { isAtLeast } from '../organizations/roles'
import { useWaiting } from '../organizations/joining'
import { type Organization, useOrganizations } from '../organizations/queries'

const FOCUS = 'focus-visible:outline-2 focus-visible:outline-white'

/** All organizations on the left, and the menu of the current one next to them. */
export function Sidebar({ organization }: { organization: Organization | undefined }) {
  return (
    <div className="grid h-full grid-cols-[4.75rem_minmax(0,1fr)] bg-brand text-[0.94rem] text-white">
      <Rail currentId={organization?.id} />
      {organization ? <OrganizationMenu organization={organization} /> : <GeneralMenu />}
    </div>
  )
}

function Rail({ currentId }: { currentId: string | undefined }) {
  const { user } = useAuth()
  const { data: organizations } = useOrganizations()

  // There may be more organizations than fit on the screen.
  const current = useRef<HTMLAnchorElement>(null)
  useEffect(() => {
    current.current?.scrollIntoView({ block: 'nearest' })
  }, [currentId])

  const tile = `grid size-11.5 shrink-0 place-items-center rounded-[0.81rem] font-display text-lg font-bold focus-visible:outline-offset-3 ${FOCUS}`
  return (
    <div className="flex min-h-0 flex-col items-center bg-brand-deep pt-5.75 pb-5">
      <Link to="/" title="Start page" className={`rounded-lg focus-visible:outline-offset-2 ${FOCUS}`}>
        <Logo className="size-8" />
        <span className="sr-only">{APP_NAME}, start page</span>
      </Link>
      {user && (
        <>
          <nav
            aria-label="Your organizations"
            className="mt-4.25 mb-3 flex min-h-0 w-full flex-col items-center gap-3 overflow-y-auto py-1.5 [scrollbar-width:none]"
          >
            {organizations?.map(({ id, name, color }) => (
              <Link
                key={id}
                ref={id === currentId ? current : undefined}
                to={`/organizations/${id}`}
                title={name}
                aria-label={name}
                aria-current={id === currentId ? 'true' : undefined}
                data-color={color}
                className={`${tile} bg-brand transition-transform hover:scale-106 aria-[current]:shadow-[0_0_0_3px_var(--brand-deep),0_0_0_5.5px_white]`}
              >
                {initial(name)}
              </Link>
            ))}
            <Link
              to="/organizations"
              title="Join or create an organization"
              aria-label="Join or create an organization"
              className={`${tile} border-[1.5px] border-dashed border-white/50 hover:bg-white/10`}
            >
              <Icon name="plus" />
            </Link>
          </nav>
          <Link
            to="/account"
            title="Your account"
            aria-label="Your account"
            className={`mt-auto grid size-10.5 shrink-0 place-items-center rounded-full bg-white font-bold text-brand hover:bg-brand-tint focus-visible:outline-offset-2 ${FOCUS}`}
          >
            {initial(user.name ?? user.email)}
          </Link>
        </>
      )}
    </div>
  )
}

function OrganizationMenu({ organization }: { organization: Organization }) {
  const { id, name, my_role } = organization
  const isManager = isAtLeast(my_role, 'admin')
  const page = (path: string) => `/organizations/${id}/${path}`
  return (
    <Menu label={name} title={name} subtitle={ROLE_TEXTS[my_role]} bottom={<Mode organizationId={id} />}>
      <MenuItem to={`/organizations/${id}`} end icon="overview">
        Overview
      </MenuItem>
      <MenuItem to={page('chat')} icon="chat">
        Chat
      </MenuItem>
      <MenuItem to={page('documents')} icon="documents">
        Documents
      </MenuItem>
      <MenuItem to={page('workflows')} icon="workflows">
        Workflows
      </MenuItem>
      <MenuItem to={page('members')} icon="members">
        Members
        {isManager && <WaitingCount organizationId={id} />}
      </MenuItem>
      {/* Only hides the link; the server refuses the others as well. */}
      {isManager && (
        <MenuItem to={page('analytics')} icon="analytics">
          Analytics
        </MenuItem>
      )}
    </Menu>
  )
}

/** For pages that belong to no organization. The status can be seen without signing in. */
function GeneralMenu() {
  const { status, user } = useAuth()
  const subtitle = user
    ? `Signed in as ${user.name ?? user.email}`
    : status === 'signed-out' && 'You are not signed in'
  return (
    <Menu
      label="General"
      title={APP_NAME}
      subtitle={subtitle}
      bottom={
        user ? (
          <SignOut />
        ) : (
          status === 'signed-out' && (
            <Link to="/login" className={BOTTOM_LINK}>
              <Icon name="account" className="size-5 shrink-0" />
              Sign in
            </Link>
          )
        )
      }
    >
      {user && (
        <>
          <MenuItem to="/organizations" end icon="organizations">
            Organizations
          </MenuItem>
          <MenuItem to="/account" icon="account">
            Your account
          </MenuItem>
        </>
      )}
      <MenuItem to="/status" icon="status">
        Status
      </MenuItem>
    </Menu>
  )
}

function Menu({
  label,
  title,
  subtitle,
  bottom,
  children,
}: {
  label: string
  title: string
  subtitle: ReactNode
  bottom: ReactNode
  children: ReactNode
}) {
  return (
    <div className="flex min-h-0 flex-col overflow-y-auto pt-6 pb-5.5 [scrollbar-width:none]">
      <p
        title={title}
        className="mr-5 ml-5.5 line-clamp-4 shrink-0 font-display text-[1.44rem] leading-[1.15] font-bold tracking-[-0.01em] text-balance wrap-anywhere"
      >
        {title}
      </p>
      <p className="mt-1 mr-5 mb-6 ml-5.5 min-h-5 shrink-0 text-[0.84rem] wrap-anywhere text-white/90">
        {subtitle}
      </p>
      <nav aria-label={label} className="shrink-0 pl-2.5">
        {children}
      </nav>
      <div className="mt-auto shrink-0 pt-6 pr-5 pl-5.5 text-[0.81rem] leading-[1.35]">{bottom}</div>
    </div>
  )
}

const ITEM = 'relative flex h-12 items-center gap-3 rounded-l-[0.81rem] pr-3.5 pl-3'

/** `end`: selected only at exactly this address, and not at longer ones that begin with it. */
function MenuItem({
  to,
  end,
  icon,
  children,
}: {
  to: string
  end?: boolean
  icon: IconName
  children: ReactNode
}) {
  return (
    <NavLink
      to={to}
      end={end}
      className={({ isActive }) =>
        isActive
          ? `${ITEM} joins-right bg-white font-bold text-brand focus-visible:outline-2 focus-visible:-outline-offset-4 focus-visible:outline-brand`
          : `${ITEM} font-medium hover:bg-white/10 focus-visible:-outline-offset-4 ${FOCUS}`
      }
    >
      <Icon name={icon} className="size-5 shrink-0" />
      {children}
    </NavLink>
  )
}

/** Nobody gets an email about this, so it is how owners and admins notice that somebody wants to join. */
function WaitingCount({ organizationId }: { organizationId: string }) {
  const { data: people } = useWaiting(organizationId)
  if (!people?.length) return null
  return (
    <span
      title={`${people.length} waiting for approval`}
      className="ml-auto rounded-[0.56rem] bg-white px-2 py-px text-xs font-bold text-brand in-aria-[current]:bg-brand in-aria-[current]:text-white"
    >
      {people.length}
      <span className="sr-only"> waiting for approval</span>
    </span>
  )
}

/** Where questions go. The chat and the workflows say more about it. */
function Mode({ organizationId }: { organizationId: string }) {
  const { data: info } = useAIInfo(organizationId)
  if (!info) return null
  const ids = [info.provider, info.second_provider].filter((id) => id !== null)
  const names = [...new Set(ids.map((id) => providerInfo(id).name))].join(' or ')
  return (
    <p className="flex items-center gap-2.75">
      <Icon name={info.is_external ? 'warning' : 'shield'} className="size-5 shrink-0" />
      {info.is_external
        ? `AI mode. Questions are sent to ${names}.`
        : 'Test mode. Nothing leaves this server.'}
    </p>
  )
}

const BOTTOM_LINK = `flex cursor-pointer items-center gap-2.75 rounded-lg hover:underline focus-visible:outline-offset-4 ${FOCUS}`

function SignOut() {
  const { logout } = useAuth()
  const signOut = useMutation({ mutationFn: logout })
  return (
    <>
      {signOut.error && (
        <p role="alert" className="mb-3 font-semibold">
          Could not sign out. Please try again.
        </p>
      )}
      <button
        type="button"
        disabled={signOut.isPending}
        onClick={() => signOut.mutate()}
        className={BOTTOM_LINK}
      >
        <Icon name="leave" className="size-5 shrink-0" />
        Sign out
      </button>
    </>
  )
}
