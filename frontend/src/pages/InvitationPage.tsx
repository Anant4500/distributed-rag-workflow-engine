import { useMutation } from '@tanstack/react-query'
import { type ReactNode } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'

import { Button, Card, ErrorNote, TextField } from '../components/ui'
import { useAuth } from '../features/auth/AuthContext'
import { NewPasswordField } from '../features/auth/NewPasswordField'
import { useAcceptInvitation, useInvitation } from '../features/organizations/joining'

/** Opened from a personal link, whose secret is behind the "#". */
export function InvitationPage() {
  const { hash } = useLocation()
  const secret = hash.slice(1)
  return (
    <div className="mx-auto max-w-sm">
      <Card>
        {secret ? (
          <Invitation key={secret} secret={secret} />
        ) : (
          <ErrorNote>This link is not complete. Please copy all of it.</ErrorNote>
        )}
      </Card>
    </div>
  )
}

function Invitation({ secret }: { secret: string }) {
  const { status, user, joinWithInvitation, logout } = useAuth()
  const navigate = useNavigate()
  const { data: invitation, error } = useInvitation(secret)
  // Both are here and not in the forms, which disappear as soon as the person is signed in.
  const accept = useAcceptInvitation()
  const register = useMutation({ mutationFn: joinWithInvitation })

  if (register.isSuccess || accept.isSuccess) return <Loading />
  if (error) return <ErrorNote>{error.message}</ErrorNote>
  if (!invitation || status === 'loading') return <Loading />

  const isRightAccount = user?.email === invitation.email
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Join {invitation.organization_name}</h1>
      <p className="text-sm break-words text-slate-600">
        This invitation is for <strong>{invitation.email}</strong>.
      </p>
      {status === 'signed-in' && isRightAccount && (
        <Form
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
        >
          <OrganizationId />
        </Form>
      )}
      {status === 'signed-in' && !isRightAccount && (
        <div className="space-y-3 text-sm">
          <p>You are signed in as {user?.email}. Please sign out first.</p>
          <Button
            onClick={() => {
              logout().catch(() => window.alert('Could not sign out. Please try again.'))
            }}
          >
            Sign out
          </Button>
        </div>
      )}
      {status !== 'signed-in' && invitation.has_account && (
        <div className="space-y-3 text-sm">
          <p>You have an account already. Sign in, and enter the organization ID after that.</p>
          <Link
            to="/login"
            state={{ from: `/invitation#${secret}`, email: invitation.email }}
            className="inline-block rounded-lg bg-slate-900 px-4 py-2 font-medium text-white hover:bg-slate-700"
          >
            Sign in to continue
          </Link>
        </div>
      )}
      {status !== 'signed-in' && !invitation.has_account && (
        <Form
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
          <TextField label="Your name" name="name" autoComplete="name" maxLength={100} required />
          <NewPasswordField label="Choose a password" name="password" />
          <OrganizationId />
        </Form>
      )}
    </div>
  )
}

const Loading = () => <p className="text-sm text-slate-500">Loading…</p>

function OrganizationId() {
  return (
    <TextField
      label="Organization ID"
      name="code"
      hint="Such as ACME-7K3P-9QXM. You get it from the organization, separately from this link. You need it only once."
      autoComplete="off"
      autoCapitalize="characters"
      spellCheck={false}
      maxLength={60}
      required
    />
  )
}

function Form({
  pending,
  error,
  onSubmit,
  children,
}: {
  pending: boolean
  error: Error | null
  onSubmit: (data: FormData) => void
  children: ReactNode
}) {
  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault()
        onSubmit(new FormData(event.currentTarget))
      }}
    >
      {children}
      {error && <ErrorNote>{error.message}</ErrorNote>}
      <Button type="submit" disabled={pending} className="w-full">
        {pending ? 'Please wait…' : 'Join'}
      </Button>
    </form>
  )
}
