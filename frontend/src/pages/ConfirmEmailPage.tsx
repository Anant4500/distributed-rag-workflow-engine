import { useMutation } from '@tanstack/react-query'
import { useLocation, useNavigate } from 'react-router'

import { ApiError } from '../api/client'
import { APP_NAME } from '../brand'
import { MainButton, Problem } from '../components/fields'
import { Icon } from '../components/Icon'
import { usePageTitle } from '../components/usePageTitle'
import { useAuth } from '../features/auth/AuthContext'
import { Entrance, JOINED, SideTitle } from '../features/auth/Entrance'
import { LinkProblem } from '../features/auth/LinkProblem'

const TITLE =
  'font-display text-[1.7rem] leading-tight font-bold tracking-[-0.018em] lg:text-[2.1rem]'

/**
 * Opened from the email after creating an account. The link alone is not enough: somebody else may have
 * used this address, and must not get their account confirmed by a click of its owner.
 */
export function ConfirmEmailPage() {
  usePageTitle('Confirm your address', APP_NAME)
  const secret = useLocation().hash.slice(1)
  const { status, user, confirmEmail, logout, retry } = useAuth()
  const navigate = useNavigate()
  const confirm = useMutation({ mutationFn: confirmEmail })
  const signOut = useMutation({ mutationFn: logout })
  const code = confirm.error instanceof ApiError ? confirm.error.code : ''

  if (!secret) {
    return (
      <LinkProblem title="This link is not complete">
        Please copy all of it, and try again.
      </LinkProblem>
    )
  }
  if (code === 'link_expired' || code === 'link_not_found') {
    return (
      <LinkProblem
        title={code === 'link_expired' ? 'This link has expired' : 'This link does not work'}
        wayOut={{ to: '/account', label: 'Get a new link' }}
      >
        {code === 'link_expired'
          ? 'Links work for 24 hours. You can get a new one on the page of your account.'
          : 'It may have been replaced by a newer one. You can get a new one on the page of your account.'}
      </LinkProblem>
    )
  }
  if (status === 'loading') return <p className="p-6 text-quiet">Loading…</p>

  const isDone = status === 'signed-in' && !user?.must_confirm_email
  return (
    <Entrance
      color="berry"
      side={
        <>
          <div className="mt-7 mb-5.5 lg:mt-21 lg:mb-11">
            <SideTitle>One more step</SideTitle>
            <p className="mt-3.5 hidden max-w-88 text-[1.06rem] text-pretty text-white/95 lg:block">
              Show that this email address is yours.
            </p>
          </div>
          <p className={`${JOINED} max-lg:hidden`}>
            <Icon name="mail" className="size-5.5" />
            Your address
          </p>
        </>
      }
      note={{ icon: 'clock', text: 'The link works for 24 hours.' }}
    >
      {status === 'error' && (
        <div className="space-y-5">
          <h1 className={TITLE}>No connection</h1>
          <Problem>The server cannot be reached.</Problem>
          <MainButton onClick={retry}>Try again</MainButton>
        </div>
      )}
      {status === 'signed-out' && (
        <>
          <h1 className={TITLE}>Sign in to confirm it</h1>
          <p className="mt-1.5 mb-7 text-pretty text-quiet">
            Use the password that you have chosen for this account. If you did not create one, just
            close this page.
          </p>
          <MainButton
            onClick={() =>
              void navigate('/login', { state: { from: `/confirm-email#${secret}` } })
            }
          >
            Sign in to continue
          </MainButton>
        </>
      )}
      {status === 'signed-in' && isDone && (
        <div role="status">
          <h1 className={TITLE}>Your address is confirmed</h1>
          <p className="mt-1.5 mb-7 text-pretty wrap-anywhere text-quiet">
            <strong className="text-ink">{user?.email}</strong> belongs to you. Now you can join or
            create an organization.
          </p>
          <MainButton onClick={() => void navigate('/', { replace: true })}>Go on</MainButton>
        </div>
      )}
      {status === 'signed-in' && !isDone && (
        <>
          <h1 className={TITLE}>Confirm your address</h1>
          <p className="mt-1.5 mb-7 text-pretty wrap-anywhere text-quiet">
            You are signed in as <strong className="text-ink">{user?.email}</strong>.
          </p>
          <div className="space-y-4">
            {confirm.error && <Problem>{confirm.error.message}</Problem>}
            {signOut.error && <Problem>Could not sign out. Please try again.</Problem>}
            {code === 'wrong_account' ? (
              <MainButton disabled={signOut.isPending} onClick={() => signOut.mutate()}>
                Sign out
              </MainButton>
            ) : (
              <MainButton disabled={confirm.isPending} onClick={() => confirm.mutate(secret)}>
                {confirm.isPending ? 'Please wait…' : 'Yes, this is my address'}
              </MainButton>
            )}
          </div>
        </>
      )}
    </Entrance>
  )
}
