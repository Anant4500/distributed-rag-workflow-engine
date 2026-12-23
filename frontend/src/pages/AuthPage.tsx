import { useMutation } from '@tanstack/react-query'
import { Link, Navigate, useLocation } from 'react-router'

import { Button, Card, ErrorNote, TextField } from '../components/ui'
import { useAuth } from '../features/auth/AuthContext'
import { NewPasswordField } from '../features/auth/NewPasswordField'

const COPY = {
  login: { title: 'Sign in', other: 'Create an account', otherPath: '/register' },
  register: {
    title: 'Create your account',
    other: 'I already have an account',
    otherPath: '/login',
  },
}

export function AuthPage({ mode }: { mode: 'login' | 'register' }) {
  const auth = useAuth()
  const location = useLocation()
  const isRegister = mode === 'register'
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
  const { title, other, otherPath } = COPY[mode]

  if (auth.status === 'signed-in') {
    // `from` is set by RequireAuth: return to the page the user first asked for.
    return <Navigate to={location.state?.from ?? '/'} replace />
  }

  return (
    <div className="mx-auto max-w-sm">
      <Card>
        <h1 className="mb-4 text-xl font-semibold">{title}</h1>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault()
            submit.mutate(new FormData(event.currentTarget))
          }}
        >
          {isRegister && (
            <TextField label="Your name" name="name" autoComplete="name" maxLength={100} required />
          )}
          <TextField
            label="Email"
            name="email"
            type="email"
            autoComplete="email"
            defaultValue={location.state?.email}
            required
          />
          {isRegister ? (
            <NewPasswordField label="Password" name="password" />
          ) : (
            <TextField
              label="Password"
              name="password"
              type="password"
              autoComplete="current-password"
              maxLength={128}
              required
            />
          )}
          {submit.error && <ErrorNote>{submit.error.message}</ErrorNote>}
          <Button type="submit" disabled={submit.isPending} className="w-full">
            {submit.isPending ? 'Please wait…' : title}
          </Button>
        </form>
        <Link
          to={otherPath}
          state={location.state}
          className="mt-4 block text-center text-sm text-blue-700 hover:underline"
        >
          {other}
        </Link>
      </Card>
    </div>
  )
}
