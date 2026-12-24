import { useMutation } from '@tanstack/react-query'
import { useRef } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router'

import { Field, MainButton, NewPassword, PasswordField, Problem } from '../components/fields'
import { APP_NAME } from '../brand'
import { usePageTitle } from '../components/usePageTitle'
import { useAuth } from '../features/auth/AuthContext'
import { Entrance, EntranceTabs, SideTitle } from '../features/auth/Entrance'

/** "Sign in" and "Create account", which differ in one field and a few words. */
export function AuthPage({ mode }: { mode: 'login' | 'register' }) {
  const auth = useAuth()
  const location = useLocation()
  const isRegister = mode === 'register'
  const form = useRef<HTMLFormElement>(null)
  usePageTitle(isRegister ? 'Create account' : 'Sign in', APP_NAME)
  const submit = useMutation({
    mutationFn: async (form: FormData) => {
      const credentials = {
        email: String(form.get('email')),
        password: String(form.get('password')),
      }
      return isRegister
        ? auth.register({ ...credentials, name: String(form.get('name')) })
        : auth.login(credentials)
    },
  })

  if (auth.status === 'signed-in') {
    // `from` is set by RequireAuth: return to the page the user first asked for.
    return <Navigate to={location.state?.from ?? '/'} replace />
  }

  return (
    <Entrance
      color="berry"
      side={
        <>
          <div className="mt-7 mb-5.5 lg:mt-21 lg:mb-11">
            <SideTitle>
              Ask your <br className="max-lg:hidden" />
              documents<span className="lg:hidden">. Get answers you can check.</span>
            </SideTitle>
            <p className="mt-3.5 hidden text-[1.06rem] text-white/95 lg:block">
              Get answers you can check.
            </p>
          </div>
          <EntranceTabs state={location.state} />
        </>
      }
      note={{
        icon: 'shield',
        text: 'Nobody sees the documents of another organization. Every request is checked.',
      }}
    >
      <h1 className="font-display text-[2.1rem] leading-tight font-bold tracking-[-0.018em] max-lg:sr-only">
        {isRegister ? 'Create your account' : 'Sign in'}
      </h1>
      <p className="mb-6 text-quiet lg:mt-1 lg:mb-7">
        {isRegister
          ? 'After that, you join an organization or create one.'
          : 'You only need your email and password.'}
      </p>
      <form
        ref={form}
        className="space-y-4.5"
        onSubmit={(event) => {
          event.preventDefault()
          submit.mutate(new FormData(event.currentTarget))
        }}
      >
        {isRegister && (
          <Field label="Your name" name="name" autoComplete="name" maxLength={100} required />
        )}
        <Field
          label="Email"
          name="email"
          type="email"
          autoComplete="email"
          defaultValue={location.state?.email}
          required
        />
        {isRegister ? (
          <NewPassword label="Password" name="password" />
        ) : (
          <div>
            <PasswordField label="Password" name="password" autoComplete="current-password" />
            <ForgotLink typedEmail={() => String(new FormData(form.current!).get('email') ?? '')} />
          </div>
        )}
        {submit.error && <Problem>{submit.error.message}</Problem>}
        <div className="pt-2">
          <MainButton type="submit" disabled={submit.isPending}>
            {submit.isPending ? 'Please wait…' : isRegister ? 'Create account' : 'Sign in'}
          </MainButton>
        </div>
      </form>
      {isRegister && (
        <p className="mt-5 text-[0.94rem] text-pretty text-quiet">
          <strong className="text-brand">Did you get an invitation link?</strong> Open it instead.
          Then nobody has to approve you.
        </p>
      )}
    </Entrance>
  )
}

/** Takes the address that was typed already to the next page. */
function ForgotLink({ typedEmail }: { typedEmail: () => string }) {
  const navigate = useNavigate()
  return (
    <p className="mt-2 text-right text-[0.9rem]">
      <Link
        to="/forgot-password"
        onClick={(event) => {
          if (event.ctrlKey || event.metaKey || event.shiftKey) return // in another tab or window
          event.preventDefault()
          void navigate('/forgot-password', { state: { email: typedEmail() } })
        }}
        className="rounded-sm font-semibold text-brand hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
      >
        Forgot your password?
      </Link>
    </p>
  )
}
