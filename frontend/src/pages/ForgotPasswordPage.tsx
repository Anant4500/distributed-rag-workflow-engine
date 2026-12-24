import { Link, useLocation } from 'react-router'

import { APP_NAME } from '../brand'
import { Field, MainButton, Problem } from '../components/fields'
import { Icon } from '../components/Icon'
import { usePageTitle } from '../components/usePageTitle'
import { useForgotPassword } from '../features/auth/accountLinks'
import { Entrance, JOINED, SideTitle } from '../features/auth/Entrance'

const TITLE =
  'font-display text-[1.7rem] leading-tight font-bold tracking-[-0.018em] lg:text-[2.1rem]'
const QUIET_LINK =
  'rounded-sm font-semibold text-brand hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'

/** Asks for the address, and sends a link to it. */
export function ForgotPasswordPage() {
  usePageTitle('Forgot password', APP_NAME)
  const location = useLocation()
  const forgot = useForgotPassword()
  return (
    <Entrance
      color="berry"
      side={
        <>
          <div className="mt-7 mb-5.5 lg:mt-21 lg:mb-11">
            <SideTitle>Forgot your password?</SideTitle>
            <p className="mt-3.5 hidden max-w-88 text-[1.06rem] text-pretty text-white/95 lg:block">
              It happens. You get a link by email, and choose a new one.
            </p>
          </div>
          <p className={`${JOINED} max-lg:hidden`}>
            <Icon name="mail" className="size-5.5" />A link by email
          </p>
        </>
      }
      note={{ icon: 'clock', text: 'The link works once, for 30 minutes.' }}
    >
      {forgot.isSuccess ? (
        <div role="status">
          <h1 className={TITLE}>Look into your mailbox</h1>
          <p className="mt-2 text-pretty wrap-anywhere text-quiet">
            If <strong className="text-ink">{forgot.data}</strong> has an account, a link is on its
            way. It works for 30 minutes.
          </p>
          <p className="mt-4 mb-7 text-pretty text-quiet">
            Nothing there after a few minutes? Look into your spam folder, and check whether the
            address is right.
          </p>
          <MainButton onClick={() => forgot.reset()}>Use another address</MainButton>
        </div>
      ) : (
        <>
          <h1 className={TITLE}>Get a link by email</h1>
          <p className="mt-1.5 mb-6 text-pretty text-quiet lg:mb-7">
            Enter the address of your account.
          </p>
          <form
            className="space-y-4.5"
            onSubmit={(event) => {
              event.preventDefault()
              forgot.mutate(String(new FormData(event.currentTarget).get('email')))
            }}
          >
            <Field
              label="Email"
              name="email"
              type="email"
              autoComplete="email"
              defaultValue={forgot.variables ?? location.state?.email}
              required
            />
            {forgot.error && <Problem>{forgot.error.message}</Problem>}
            <div className="pt-2">
              <MainButton type="submit" disabled={forgot.isPending}>
                {forgot.isPending ? 'Please wait…' : 'Send the link'}
              </MainButton>
            </div>
          </form>
        </>
      )}
      <p className="mt-5 text-[0.94rem] text-quiet">
        Do you know it again?{' '}
        <Link to="/login" className={QUIET_LINK}>
          Sign in
        </Link>
      </p>
    </Entrance>
  )
}
