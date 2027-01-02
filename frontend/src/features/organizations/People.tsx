import { useState } from 'react'
import { useNavigate } from 'react-router'

import { Confirm } from '../../components/Confirm'
import { Problem } from '../../components/fields'
import { Icon } from '../../components/Icon'
import { initial } from '../../components/initial'
import { Loading } from '../../components/Loading'
import { useAuth } from '../auth/AuthContext'
import { PART, ROLES } from './headings'
import { type Member, type Organization, type Role, useMemberActions, useMembers } from './queries'

/** Only owners decide who may do what. */
const CHOICES: Role[] = ['owner', 'admin', 'editor', 'member']
/** Whom an admin may remove. An owner may remove everybody. */
const BELOW_ADMIN: Role[] = ['editor', 'member']

/** Everybody in the organization, with their roles. */
export function People({ organization }: { organization: Organization }) {
  const { user } = useAuth()
  const navigate = useNavigate()
  const { data: members, error } = useMembers(organization.id)
  const { changeRole, remove } = useMemberActions(organization.id, (userId) => {
    // `flushSync`: at once. Otherwise the new list of organizations can be drawn before the new page, and a
    // slow computer shows "could not be found" for a moment.
    if (userId === user?.id) return navigate('/organizations', { flushSync: true })
  })
  const [leaving, setLeaving] = useState<Member | null>(null)
  const isOwner = organization.my_role === 'owner'
  const removable = isOwner ? CHOICES : organization.my_role === 'admin' ? BELOW_ADMIN : []

  if (error) return <Problem>{error.message}</Problem>
  if (!members) return <Loading />

  const isMe = (member: Member) => member.user_id === user?.id
  const nameOf = (member: Member) => member.name ?? member.email

  function leaveButton(member: Member, place: string) {
    if (!isMe(member) && !removable.includes(member.role)) return null
    return (
      <button
        type="button"
        aria-label={isMe(member) ? undefined : `Remove ${nameOf(member)}`}
        onClick={() => {
          remove.reset()
          setLeaving(member)
        }}
        className={`cursor-pointer rounded-sm text-sm font-semibold text-quiet hover:text-danger hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand ${place}`}
      >
        {isMe(member) ? 'Leave' : 'Remove'}
      </button>
    )
  }

  return (
    <section>
      <h2 className={`mb-1.5 ${PART}`}>
        {members.length} {members.length === 1 ? 'member' : 'members'}
      </h2>
      {changeRole.error && <Problem>{changeRole.error.message}</Problem>}
      <ul aria-label="Members">
        {members.map((member) => (
          <li
            key={member.user_id}
            className="flex min-h-13.25 items-center gap-3.25 border-b border-ink/8 py-2 last:border-0"
          >
            <span
              aria-hidden="true"
              className="grid size-9 shrink-0 place-items-center rounded-full bg-brand-tint text-[0.9rem] font-bold text-brand"
            >
              {initial(nameOf(member))}
            </span>
            <div className="min-w-0 grow text-[0.9rem] leading-[1.3] wrap-anywhere">
              <strong className="font-semibold">{nameOf(member)}</strong>
              {isMe(member) && ' (you)'}
              {member.name && (
                <span className="block text-[0.83rem] text-quiet">{member.email}</span>
              )}
              {leaveButton(member, 'mt-1 md:hidden')}
            </div>
            {isOwner ? (
              <span className="relative shrink-0">
                <select
                  aria-label={`Role of ${nameOf(member)}`}
                  value={member.role}
                  disabled={changeRole.isPending}
                  onChange={(event) =>
                    changeRole.mutate({ userId: member.user_id, role: event.target.value as Role })
                  }
                  className="h-9 w-26 cursor-pointer appearance-none rounded-[0.69rem] bg-brand-tint pr-8 pl-3.5 text-sm font-semibold focus-visible:outline-2 focus-visible:outline-brand md:w-28"
                >
                  {CHOICES.map((role) => (
                    <option key={role} value={role}>
                      {ROLES[role]}
                    </option>
                  ))}
                </select>
                <Icon
                  name="down"
                  className="pointer-events-none absolute top-2.25 right-2 size-4.5"
                />
              </span>
            ) : (
              <span className="shrink-0 text-sm font-semibold">{ROLES[member.role]}</span>
            )}
            {leaveButton(member, 'w-14.5 shrink-0 text-right max-md:hidden')}
          </li>
        ))}
      </ul>
      {leaving && (
        <Confirm
          title={isMe(leaving) ? `Leave ${organization.name}?` : `Remove ${nameOf(leaving)}?`}
          action={isMe(leaving) ? 'Leave' : 'Remove'}
          isDangerous
          isBusy={remove.isPending}
          error={remove.error}
          onConfirm={() =>
            remove.mutate(leaving.user_id, { onSuccess: () => setLeaving(null) })
          }
          onClose={() => setLeaving(null)}
        >
          {isMe(leaving) ? (
            <p>
              You can no longer open its documents or your chats in it. To come back, somebody has to
              invite or accept you again.
            </p>
          ) : (
            <p>
              They lose access at once. Invitations that they made are canceled. Their documents stay.
            </p>
          )}
        </Confirm>
      )}
    </section>
  )
}
