import { useMutation } from '@tanstack/react-query'
import { Link, Navigate, useLocation } from 'react-router'

import { Button, Card, ErrorNote, TextField } from '../components/ui'
import { useAuth } from '../features/auth/AuthContext'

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
  const submit = useMutation({ mutationFn: auth[mode] })
  const isRegister = mode === 'register'
  const { title, other, otherPath } = COPY[mode]

  if (auth.status === 'signed-in') {
    // `from` is set by RequireAuth: return to the page the user first asked for.
    return <Navigate to={location.state?.from ?? '/organizations'} replace />
  }

  return (
    <div className="mx-auto max-w-sm">
      <Card>
        <h1 className="mb-4 text-xl font-semibold">{title}</h1>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault()
            const form = new FormData(event.currentTarget)
            submit.mutate({
              email: String(form.get('email')),
              password: String(form.get('password')),
            })
          }}
        >
          <TextField label="Email" name="email" type="email" autoComplete="email" required />
          <TextField
            label="Password"
            name="password"
            type="password"
            autoComplete={isRegister ? 'new-password' : 'current-password'}
            minLength={isRegister ? 12 : undefined}
            maxLength={128}
            hint={isRegister ? 'At least 12 characters. A few random words work well.' : undefined}
            required
          />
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
