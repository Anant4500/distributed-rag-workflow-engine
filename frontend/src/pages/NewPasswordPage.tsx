import type { ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router'

import { ApiError } from '../api/client'
import { APP_NAME } from '../brand'
import { MainButton, NewPassword, Problem } from '../components/fields'
import { Icon } from '../components/Icon'
import { usePageTitle } from '../components/usePageTitle'
import { useAuth } from '../features/auth/AuthContext'
import { useNewPassword, usePasswordLink } from '../features/auth/accountLinks'
import { Entrance, JOINED, SideTitle } from '../features/auth/Entrance'
import { LinkProblem } from '../features/auth/LinkProblem'

/** Opened from the email after "Forgot password". The secret of the link is behind the "#". */
export function NewPasswordPage() {
  usePageTitle('New password', APP_NAME)
  const secret = useLocation().hash.slice(1)
  return secret ? <ChoosePassword key={secret} secret={secret} /> : <Broken code="incomplete" />
}

const TITLE =
  'font-display text-[1.7rem] leading-tight font-bold tracking-[-0.018em] lg:text-[2.1rem]'
const codeOf = (error: Error | null) => (error instanceof ApiError ? error.code : '')

function ChoosePassword({ secret }: { secret: string }) {
  const { status, user, logout } = useAuth()
  const navigate = useNavigate()
  const choose = useNewPassword()
  // Only after it is known who is signed in, which clears what was loaded before. And not again after it
  // was used, because then it is gone.
  const { data: link, error } = usePasswordLink(secret, status !== 'loading' && choose.isIdle)

  if (choose.isSuccess) {
    const { email } = choose.data
    const isSomebodyElse = status === 'signed-in' && user?.email !== email
    return (
      <Frame>
        <div role="status">
          <h1 className={TITLE}>Your password was changed</h1>
          <p className="mt-2 mb-7 text-pretty wrap-anywhere text-quiet">
            {isSomebodyElse ? (
              <>
                It is the one of <strong className="text-ink">{email}</strong>. You are still signed
                in as <strong className="text-ink">{user?.email}</strong>.
              </>
            ) : (
              'All browsers and devices were signed out. Now sign in with the new one.'
            )}
          </p>
        </div>
        {isSomebodyElse ? (
          <MainButton onClick={() => void navigate('/')}>Go on</MainButton>
        ) : (
          <MainButton
            onClick={async () => {
              // The session here has ended on the server. If telling it fails, nothing is lost.
              if (status === 'signed-in') await logout().catch(() => {})
              void navigate('/login', { replace: true, state: { email } })
            }}
          >
            Sign in
          </MainButton>
        )}
      </Frame>
    )
  }
  if (error) return <Broken code={codeOf(error)} message={error.message} />
  if (codeOf(choose.error) in PROBLEMS) return <Broken code={codeOf(choose.error)} />
  if (!link) return <p className="p-6 text-quiet">Loading…</p>
  return (
    <Frame>
      <h1 className={TITLE}>Choose a new password</h1>
      <p className="mt-1.5 mb-6 wrap-anywhere text-quiet lg:mb-7">
        For the account <strong className="text-ink">{link.email}</strong>.
      </p>
      <form
        className="space-y-4.5"
        onSubmit={(event) => {
          event.preventDefault()
          const password = String(new FormData(event.currentTarget).get('password'))
          choose.mutate({ secret, new_password: password })
        }}
      >
        {/* Password managers save the new password under this address. */}
        <input type="hidden" name="email" autoComplete="username" value={link.email} />
        <NewPassword label="New password" name="password" />
        {choose.error && <Problem>{choose.error.message}</Problem>}
        <div className="pt-2">
          <MainButton type="submit" disabled={choose.isPending}>
            {choose.isPending ? 'Please wait…' : 'Save the new password'}
          </MainButton>
        </div>
      </form>
    </Frame>
  )
}

function Frame({ children }: { children: ReactNode }) {
  return (
    <Entrance
      color="berry"
      side={
        <>
          <div className="mt-7 mb-5.5 lg:mt-21 lg:mb-11">
            <SideTitle>A new password</SideTitle>
            <p className="mt-3.5 hidden max-w-88 text-[1.06rem] text-pretty text-white/95 lg:block">
              The old one stops working, and you are signed out everywhere.
            </p>
          </div>
          <p className={`${JOINED} max-lg:hidden`}>
            <Icon name="shield" className="size-5.5" />
            New password
          </p>
        </>
      }
      note={{ icon: 'mail', text: 'You also get an email about the change.' }}
    >
      {children}
    </Entrance>
  )
}

const PROBLEMS: Record<string, { title: string; text: string }> = {
  incomplete: { title: 'This link is not complete', text: 'Please copy all of it, and try again.' },
  link_not_found: {
    title: 'This link does not work',
    text: 'It may have been used, or replaced by a newer one. Only the newest link works.',
  },
  link_expired: { title: 'This link has expired', text: 'Links work for 30 minutes.' },
}

function Broken({ code, message = '' }: { code: string; message?: string }) {
  const { title, text } = PROBLEMS[code] ?? { title: 'This link could not be opened', text: message }
  return (
    <LinkProblem title={title} wayOut={{ to: '/forgot-password', label: 'Get a new link' }}>
      {text}
    </LinkProblem>
  )
}
