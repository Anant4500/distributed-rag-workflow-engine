import { useNavigate, useParams } from 'react-router'

import { Card, ErrorNote, Select } from '../components/ui'
import { useAuth } from '../features/auth/AuthContext'
import { InvitationsCard } from '../features/organizations/InvitationsCard'
import { OrganizationIdCard } from '../features/organizations/OrganizationIdCard'
import {
  type Member,
  type Role,
  useMemberActions,
  useMembers,
  useOrganizations,
} from '../features/organizations/queries'
import { WaitingList } from '../features/organizations/WaitingList'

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
  const { changeRole, remove } = useMemberActions(organizationId)

  const organization = organizations?.find((item) => item.id === organizationId)
  const roles = manageableRoles(organization?.my_role)
  const mayInvite = roles.length > 0
  const isOwner = organization?.my_role === 'owner'
  const actionError = changeRole.error ?? remove.error

  if (isPending) return <p className="text-sm text-slate-500">Loading…</p>
  if (error) return <ErrorNote>{error.message}</ErrorNote>

  // Clear the previous action's error, so an old message never sits next to a new success.
  function resetErrors() {
    changeRole.reset()
    remove.reset()
  }

  function removeMember(member: Member) {
    const isMe = member.user_id === user?.id
    const question = isMe
      ? 'Leave this organization?'
      : `Remove ${member.name ?? member.email}? Invitations that they made are canceled.`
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
      {actionError && <ErrorNote>{actionError.message}</ErrorNote>}
      {/* Hidden from members, who are refused by the server as well. */}
      {mayInvite && <WaitingList organizationId={organizationId} />}
      <Card>
        <h2 className="mb-2 text-lg font-semibold">Members ({members.length})</h2>
        <ul className="divide-y divide-slate-100">
          {members.map((member) => {
            const isMe = member.user_id === user?.id
            const canManage = roles.includes(member.role)
            return (
              <li key={member.user_id} className="flex flex-wrap items-center gap-3 py-3 text-sm">
                <span className="min-w-0 grow break-words">
                  {member.name && <span className="font-medium">{member.name} </span>}
                  <span className={member.name ? 'text-slate-500' : ''}>{member.email}</span>
                  {isMe && <span className="text-slate-500"> (you)</span>}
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
      {mayInvite && (
        <>
          <InvitationsCard organizationId={organizationId} isOwner={isOwner} />
          <OrganizationIdCard organizationId={organizationId} isOwner={isOwner} />
        </>
      )}
    </div>
  )
}
