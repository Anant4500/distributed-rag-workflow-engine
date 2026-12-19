import { Link, useNavigate } from 'react-router'

import { Button, Card, ErrorNote, TextField } from '../components/ui'
import { useCreateOrganization, useOrganizations } from '../features/organizations/queries'

export function OrganizationsPage() {
  const { data: organizations, error, isPending } = useOrganizations()
  const create = useCreateOrganization()
  const navigate = useNavigate()

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Your organizations</h1>
      <Card>
        {isPending && <p className="text-sm text-slate-500">Loading…</p>}
        {error && <ErrorNote>{error.message}</ErrorNote>}
        {organizations?.length === 0 && (
          <p className="text-sm text-slate-600">
            You're not in an organization yet. Create one below, or ask an admin to add you by
            email.
          </p>
        )}
        <ul className="divide-y divide-slate-100">
          {organizations?.map((organization) => (
            <li key={organization.id} className="flex items-center justify-between py-3 text-sm">
              <Link
                to={`/organizations/${organization.id}`}
                className="font-medium text-blue-700 hover:underline"
              >
                {organization.name}
              </Link>
              <span className="text-slate-500">{organization.my_role}</span>
            </li>
          ))}
        </ul>
      </Card>
      <Card>
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(event) => {
            event.preventDefault()
            const name = String(new FormData(event.currentTarget).get('name'))
            create.mutate(name, {
              onSuccess: (organization) => void navigate(`/organizations/${organization.id}`),
            })
          }}
        >
          <div className="min-w-56 grow">
            <TextField label="New organization" name="name" minLength={2} maxLength={100} required />
          </div>
          <Button type="submit" disabled={create.isPending}>
            Create
          </Button>
        </form>
        {create.error && (
          <div className="mt-3">
            <ErrorNote>{create.error.message}</ErrorNote>
          </div>
        )}
      </Card>
    </div>
  )
}
