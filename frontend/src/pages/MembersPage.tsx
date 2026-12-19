import { useNavigate, useParams } from 'react-router'

import { Button, Card, ErrorNote, Select, TextField } from '../components/ui'
import { useAuth } from '../features/auth/AuthContext'
import {
  type Member,
  type Role,
  useMemberActions,
  useMembers,
  useOrganizations,
} from '../features/organizations/queries'

const ROLES: Role[] = ['member', 'admin', 'owner']

/** Mirrors the server's rules to hide controls that would be refused. The server decides. */
function manageableRoles(myRole: Role | undefined): Role[] {
  if (myRole === 'owner') return ROLES
  return myRole === 'admin' ? ['member'] : []
}

export function MembersPage() {
  const { organizationId = '' } = useParams()
  // `key` resets form input and error messages when switching organization.
  return <Members key={organizationId} organizationId={organizationId} />
}

function Members({ organizationId }: { organizationId: string }) {
  const { user } = useAuth()
  const navigate = useNavigate()
  const { data: organizations } = useOrganizations()
  const { data: members, error, isPending } = useMembers(organizationId)
  const { add, changeRole, remove } = useMemberActions(organizationId)

  const organization = organizations?.find((item) => item.id === organizationId)
  const roles = manageableRoles(organization?.my_role)
  const actionError = add.error ?? changeRole.error ?? remove.error

  if (isPending) return <p className="text-sm text-slate-500">Loading…</p>
  if (error) return <ErrorNote>{error.message}</ErrorNote>

  // Clear the previous action's error, so an old message never sits next to a new success.
  function resetErrors() {
    add.reset()
    changeRole.reset()
    remove.reset()
  }

  function removeMember(member: Member) {
    const isMe = member.user_id === user?.id
    const question = isMe ? 'Leave this organization?' : `Remove ${member.email}?`
    if (!window.confirm(question)) return
    resetErrors()
    if (isMe) {
      // Await here: this component disappears once the membership is gone.
      remove.mutateAsync(member.user_id).then(
        () => navigate('/organizations'),
        () => {}, // shown through remove.error
      )
    } else {
      remove.mutate(member.user_id)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">{organization?.name}</h1>
        <p className="mt-1 text-sm text-slate-600">Your role: {organization?.my_role}</p>
      </div>
      {actionError && <ErrorNote>{actionError.message}</ErrorNote>}
      <Card>
        <h2 className="mb-2 text-lg font-semibold">Members</h2>
        <ul className="divide-y divide-slate-100">
          {members.map((member) => {
            const isMe = member.user_id === user?.id
            const canManage = roles.includes(member.role)
            return (
              <li key={member.user_id} className="flex flex-wrap items-center gap-3 py-3 text-sm">
                <span className="grow">
                  {member.email} {isMe && <span className="text-slate-500">(you)</span>}
                </span>
                {canManage && roles.length > 1 ? (
                  <Select
                    aria-label={`Role of ${member.email}`}
                    value={member.role}
                    disabled={changeRole.isPending}
                    onChange={(event) => {
                      resetErrors()
                      changeRole.mutate({
                        userId: member.user_id,
                        role: event.target.value as Role,
                      })
                    }}
                  >
                    {roles.map((role) => (
                      <option key={role}>{role}</option>
                    ))}
                  </Select>
                ) : (
                  <span className="text-slate-500">{member.role}</span>
                )}
                {(canManage || isMe) && (
                  <button
                    type="button"
                    className="text-red-700 hover:underline"
                    onClick={() => removeMember(member)}
                  >
                    {isMe ? 'Leave' : 'Remove'}
                  </button>
                )}
              </li>
            )
          })}
        </ul>
      </Card>
      {roles.length > 0 && (
        <Card>
          <form
            className="flex flex-wrap items-end gap-3"
            onSubmit={(event) => {
              event.preventDefault()
              resetErrors()
              const form = event.currentTarget
              const data = new FormData(form)
              add.mutate(
                { email: String(data.get('email')), role: data.get('role') as Role },
                { onSuccess: () => form.reset() },
              )
            }}
          >
            <div className="min-w-56 grow">
              <TextField label="Add a registered user" name="email" type="email" required />
            </div>
            <Select name="role" aria-label="Role">
              {roles.map((role) => (
                <option key={role}>{role}</option>
              ))}
            </Select>
            <Button type="submit" disabled={add.isPending}>
              Add
            </Button>
          </form>
        </Card>
      )}
    </div>
  )
}
