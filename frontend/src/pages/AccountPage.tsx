import { useMutation } from '@tanstack/react-query'

import { Button, Card, ErrorNote, SuccessNote, TextField } from '../components/ui'
import { useAuth } from '../features/auth/AuthContext'
import { NewPasswordField } from '../features/auth/NewPasswordField'

export function AccountPage() {
  const { user } = useAuth()
  return (
    <div className="mx-auto max-w-lg space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Your account</h1>
        <p className="mt-1 text-sm break-words text-slate-600">{user?.email}</p>
      </div>
      <NameCard />
      <PasswordCard />
    </div>
  )
}

function NameCard() {
  const { user, updateName } = useAuth()
  const save = useMutation({ mutationFn: updateName })
  return (
    <Card>
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault()
          save.mutate(String(new FormData(event.currentTarget).get('name')))
        }}
      >
        <h2 className="text-lg font-semibold">Name</h2>
        <TextField
          label="Your name"
          name="name"
          hint="Others in your organizations see it."
          autoComplete="name"
          defaultValue={user?.name ?? ''}
          maxLength={100}
          required
        />
        {save.error && <ErrorNote>{save.error.message}</ErrorNote>}
        {save.isSuccess && <SuccessNote>Your name was saved.</SuccessNote>}
        <Button type="submit" disabled={save.isPending}>
          Save
        </Button>
      </form>
    </Card>
  )
}

function PasswordCard() {
  const { user, changePassword } = useAuth()
  const change = useMutation({ mutationFn: changePassword })
  return (
    <Card>
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault()
          const form = event.currentTarget
          const data = new FormData(form)
          change.mutate(
            {
              current_password: String(data.get('current')),
              new_password: String(data.get('new')),
            },
            { onSuccess: () => form.reset() },
          )
        }}
      >
        <div>
          <h2 className="text-lg font-semibold">Password</h2>
          <p className="mt-1 text-sm text-slate-600">
            You stay signed in here. All other browsers and devices are signed out within 15
            minutes.
          </p>
        </div>
        <input type="hidden" name="email" autoComplete="username" value={user?.email ?? ''} />
        <TextField
          label="Current password"
          name="current"
          type="password"
          autoComplete="current-password"
          maxLength={128}
          required
        />
        <NewPasswordField label="New password" name="new" />
        {change.error && <ErrorNote>{change.error.message}</ErrorNote>}
        {change.isSuccess && <SuccessNote>Your password was changed.</SuccessNote>}
        <Button type="submit" disabled={change.isPending}>
          Change password
        </Button>
      </form>
    </Card>
  )
}
