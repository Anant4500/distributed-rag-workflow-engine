import { Link, useNavigate } from 'react-router'

import { Button, Card, ErrorNote, SuccessNote, TextField } from '../components/ui'
import { useMyRequestActions, useMyRequests } from '../features/organizations/joining'
import { useCreateOrganization, useOrganizations } from '../features/organizations/queries'

export function OrganizationsPage() {
  const { data: requests } = useMyRequests()
  const isWaiting = requests?.some((request) => request.status === 'waiting') ?? false
  // While somebody waits, the organization can appear here at any moment.
  const { data: organizations, error, isPending } = useOrganizations(isWaiting ? 15_000 : false)

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Your organizations</h1>
      <Card>
        {isPending && <p className="text-sm text-slate-500">Loading…</p>}
        {error && <ErrorNote>{error.message}</ErrorNote>}
        {organizations?.length === 0 && (
          <p className="text-sm text-slate-600">
            You're not in an organization yet. If you have an invitation link, open it. Otherwise,
            join with an organization ID or create a new organization below.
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
      <JoinCard />
      <CreateCard />
    </div>
  )
}

/** Asking to join without an invitation, and what became of earlier requests. */
function JoinCard() {
  const { data: requests } = useMyRequests()
  const { ask, takeBack } = useMyRequestActions()
  const error = ask.error ?? takeBack.error
  // Only until somebody decides, which can happen while this page is open.
  const asked = requests?.find(({ id, status }) => id === ask.data?.id && status === 'waiting')

  return (
    <Card>
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(event) => {
          event.preventDefault()
          const form = event.currentTarget
          takeBack.reset()
          ask.mutate(String(new FormData(form).get('code')), { onSuccess: () => form.reset() })
        }}
      >
        <div className="min-w-56 grow">
          <TextField
            label="Join with an organization ID"
            name="code"
            placeholder="ACME-7K3P-9QXM"
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            maxLength={60}
            required
          />
        </div>
        <Button type="submit" disabled={ask.isPending}>
          Ask to join
        </Button>
      </form>
      <p className="mt-2 text-xs text-slate-500">
        You get the ID from the organization. An owner or admin then accepts or rejects you.
      </p>
      <div className="mt-3 space-y-3 empty:hidden">
        {error && <ErrorNote>{error.message}</ErrorNote>}
        {asked && (
          <SuccessNote>
            You asked to join {asked.organization_name}. Please wait for the decision.
          </SuccessNote>
        )}
      </div>
      {!!requests?.length && (
        <ul aria-label="Your requests" className="mt-4 divide-y divide-slate-100 border-t border-slate-100">
          {requests.map((request) => (
            <li key={request.id} className="flex flex-wrap items-center gap-3 py-3 text-sm">
              <span className="min-w-0 grow break-words">{request.organization_name}</span>
              {request.status === 'waiting' ? (
                <>
                  <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs text-amber-900">
                    Waiting for approval
                  </span>
                  <button
                    type="button"
                    aria-label={`Take back the request for ${request.organization_name}`}
                    className="text-red-700 hover:underline disabled:opacity-50"
                    disabled={takeBack.isPending}
                    onClick={() => {
                      ask.reset()
                      takeBack.mutate(request.id)
                    }}
                  >
                    Take back
                  </button>
                </>
              ) : (
                <span className="rounded-full bg-red-100 px-2 py-0.5 text-xs text-red-800">
                  Rejected
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

function CreateCard() {
  const create = useCreateOrganization()
  const navigate = useNavigate()
  return (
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
  )
}
