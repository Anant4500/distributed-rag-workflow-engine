import { useMutation } from '@tanstack/react-query'
import { type ReactNode } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'

import { ApiError, type Schema } from '../api/client'
import { Field, MainButton, NewPassword, Problem } from '../components/fields'
import { APP_NAME } from '../brand'
import { Icon } from '../components/Icon'
import { initial } from '../components/initial'
import { usePageTitle } from '../components/usePageTitle'
import { useAuth } from '../features/auth/AuthContext'
import { Entrance, JOINED, SideTitle } from '../features/auth/Entrance'
import { useAcceptInvitation, useInvitation } from '../features/organizations/joining'

/** Opened from a personal link, whose secret is behind the "#". */
export function InvitationPage() {
  usePageTitle('Invitation', APP_NAME)
  const { hash } = useLocation()
  const secret = hash.slice(1)
  return secret ? <Invitation key={secret} secret={secret} /> : <BrokenLink code="incomplete" />
}

const ROLES: Record<Schema<'InvitationPreview'>['role'], string> = {
  member: 'You will be a member. You can ask questions, add documents and start workflows.',
  admin: 'You will be an admin. You can also invite people, and decide who joins and what external AI may read.',
  owner: 'You will be an owner.', // nobody can be invited as one
}

const day = (date: string) =>
  new Date(date).toLocaleDateString('en-GB', { day: 'numeric', month: 'long' })

function Invitation({ secret }: { secret: string }) {
  const { status, user, joinWithInvitation, logout } = useAuth()
  const navigate = useNavigate()
  // These are here and not in the forms, which disappear as soon as the person is signed in.
  const accept = useAcceptInvitation()
  const register = useMutation({ mutationFn: joinWithInvitation })
  const signOut = useMutation({ mutationFn: logout })
  // Signing in clears what was loaded before. So the link is looked up after that is known, and not
  // again after it was used.
  const canLookUp = status !== 'loading' && !register.isPending && !register.isSuccess
  const { data: invitation, error } = useInvitation(secret, canLookUp)

  if (register.isSuccess || accept.isSuccess) return <Loading />
  if (error) return <BrokenLink code={codeOf(error)} message={error.message} />
  // The last wrong ID locks the link while the page is open.
  for (const { error } of [accept, register]) {
    if (codeOf(error) in BROKEN) return <BrokenLink code={codeOf(error)} />
  }
  if (!invitation || status === 'loading') return <Loading />

  const { organization_name: name } = invitation
  const isRightAccount = user?.email === invitation.email
  return (
    <Entrance
      color={invitation.organization_color}
      side={
        <>
          <span
            aria-hidden="true"
            className="mt-6 grid size-13 place-items-center rounded-[0.94rem] bg-white font-display text-2xl font-bold text-brand lg:mt-22 lg:size-18.5 lg:rounded-[1.3rem] lg:text-[2.1rem]"
          >
            {initial(name)}
          </span>
          <div className="mt-3.5 mb-6 lg:mt-6.5 lg:mb-9">
            <SideTitle>{name} invites you</SideTitle>
            <p className="mt-3 hidden max-w-102 text-pretty text-white/95 lg:block lg:text-[1.06rem]">
              {ROLES[invitation.role]}
            </p>
          </div>
          <p className={`${JOINED} max-lg:hidden`}>
            <Icon name="mail" className="size-5.5" />
            Your invitation
          </p>
        </>
      }
      note={{ icon: 'clock', text: `The link works once, until ${day(invitation.expires_at)}.` }}
    >
      <h1 className="font-display text-[2.1rem] leading-tight font-bold tracking-[-0.018em] max-lg:sr-only">
        Join {name}
      </h1>
      <p className="mb-5 text-quiet lg:mt-1 lg:mb-7">
        This invitation is for <strong className="text-ink">{invitation.email}</strong>.
      </p>
      {status === 'signed-in' && isRightAccount && (
        <JoinForm
          organization={name}
          pending={accept.isPending}
          error={accept.error}
          onSubmit={(data) =>
            accept.mutate(
              { secret, organization_code: String(data.get('code')) },
              {
                onSuccess: ({ id }) => void navigate(`/organizations/${id}`, { replace: true }),
              },
            )
          }
        />
      )}
      {status === 'signed-in' && !isRightAccount && (
        <div className="space-y-5">
          <p>
            You are signed in as <strong>{user?.email}</strong>. Please
            sign out first.
          </p>
          {signOut.error && <Problem>Could not sign out. Please try again.</Problem>}
          <MainButton disabled={signOut.isPending} onClick={() => signOut.mutate()}>
            Sign out
          </MainButton>
        </div>
      )}
      {status !== 'signed-in' && invitation.has_account && (
        <div className="space-y-5">
          <p>You have an account already. Sign in, and enter the organization ID after that.</p>
          <MainButton
            onClick={() =>
              void navigate('/login', {
                state: { from: `/invitation#${secret}`, email: invitation.email },
              })
            }
          >
            Sign in to continue
          </MainButton>
        </div>
      )}
      {status !== 'signed-in' && !invitation.has_account && (
        <JoinForm
          organization={name}
          pending={register.isPending}
          error={register.error}
          onSubmit={(data) =>
            register.mutate(
              {
                secret,
                name: String(data.get('name')),
                password: String(data.get('password')),
                organization_code: String(data.get('code')),
              },
              { onSuccess: () => void navigate('/', { replace: true }) },
            )
          }
        >
          {/* Password managers save the account under this address. */}
          <input type="hidden" name="email" autoComplete="username" value={invitation.email} />
          <Field label="Your name" name="name" autoComplete="name" maxLength={100} required />
          <NewPassword label="Choose a password" name="password" />
        </JoinForm>
      )}
    </Entrance>
  )
}

/** Ends with the organization ID, which everybody who joins must enter. */
function JoinForm({
  organization,
  pending,
  error,
  onSubmit,
  children,
}: {
  organization: string
  pending: boolean
  error: Error | null
  onSubmit: (data: FormData) => void
  children?: ReactNode
}) {
  const isWrongId = codeOf(error) === 'wrong_organization_code'
  return (
    <form
      className="space-y-4.5"
      onSubmit={(event) => {
        event.preventDefault()
        onSubmit(new FormData(event.currentTarget))
      }}
    >
      {children}
      <Field
        label="Organization ID"
        name="code"
        placeholder="For example ABCD-7K3P-9QXM"
        hint={`You get it from ${organization}, separately from this link. You need it only once.`}
        problem={isWrongId ? error?.message : null}
        autoComplete="off"
        autoCapitalize="characters"
        spellCheck={false}
        maxLength={60}
        required
      />
      {error && !isWrongId && <Problem>{error.message}</Problem>}
      <div className="pt-2">
        <MainButton type="submit" disabled={pending}>
          {pending ? 'Please wait…' : `Join ${organization}`}
        </MainButton>
      </div>
    </form>
  )
}

const Loading = () => <p className="p-6 text-quiet">Loading…</p>

const codeOf = (error: Error | null) => (error instanceof ApiError ? error.code : '')

const ASK = 'Please ask the person who invited you for a new link.'
const BROKEN: Record<string, { title: string; text: string }> = {
  incomplete: { title: 'This link is not complete', text: 'Please copy all of it, and try again.' },
  invitation_not_found: {
    title: 'This link does not work',
    text: `It may have been used, replaced or canceled. ${ASK}`,
  },
  invitation_expired: { title: 'This link has expired', text: `Links work for 7 days. ${ASK}` },
  invitation_locked: {
    title: 'This link is locked',
    text: `A wrong organization ID was entered 5 times. ${ASK}`,
  },
}

/** Nobody knows which organization it was, or must not learn it. So this page is slate grey. */
function BrokenLink({ code, message = '' }: { code: string; message?: string }) {
  const { title, text } = BROKEN[code] ?? { title: 'This link could not be opened', text: message }
  return (
    <Entrance color="slate" side={<div className="h-5.5" />}>
      <span className="mt-4 grid size-15.5 place-items-center rounded-[1.2rem] bg-brand-tint text-brand">
        <Icon name="shield" className="size-7.5" />
      </span>
      <h1 className="mt-4.5 font-display text-[1.7rem] leading-tight font-bold tracking-[-0.018em] lg:text-[2.1rem]">
        {title}
      </h1>
      <p className="mt-2 mb-7 text-pretty text-quiet">{text}</p>
      <Link
        to="/"
        className="flex h-13.5 items-center justify-center rounded-[0.94rem] bg-brand-tint font-semibold text-brand hover:bg-brand hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
      >
        Go to the start page
      </Link>
    </Entrance>
  )
}
