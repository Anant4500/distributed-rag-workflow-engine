import { useState } from 'react'

import { Confirm } from '../../components/Confirm'
import { dayOf } from '../../components/dates'
import { Problem } from '../../components/fields'
import { useAuth } from '../auth/AuthContext'
import { PART } from './headings'
import { type Invitation, type Invited, useInvitations, useJoiningActions } from './joining'

const LINK =
  'cursor-pointer rounded-sm text-sm font-semibold hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand disabled:cursor-default disabled:opacity-60'

/** Invitations that nobody has used yet, for owners and admins. */
export function Invitations({
  organizationId,
  onNewLink,
  onCanceled,
}: {
  organizationId: string
  onNewLink: (link: Invited) => void
  onCanceled: (email: string) => void
}) {
  const { user } = useAuth()
  const { data: invitations, error } = useInvitations(organizationId)
  const { renew, cancel } = useJoiningActions(organizationId)
  const [canceling, setCanceling] = useState<Invitation | null>(null)

  if (error) return <Problem>{error.message}</Problem>
  if (!invitations?.length) return null
  return (
    <section>
      <h2 className={`mb-1.5 ${PART}`}>
        {invitations.length} open {invitations.length === 1 ? 'invitation' : 'invitations'}
      </h2>
      {renew.error && <Problem>{renew.error.message}</Problem>}
      <ul aria-label="Open invitations">
        {invitations.map((invitation) => {
          const { id, email, role, invited_by_email: invitedBy, can_manage } = invitation
          return (
            <li
              key={id}
              className="flex min-h-12.25 flex-wrap items-center gap-x-5.5 gap-y-1 border-b border-ink/8 py-2.5 last:border-0"
            >
              <div className="min-w-0 grow text-[0.9rem] leading-[1.35] wrap-anywhere max-md:basis-full">
                <strong className="font-semibold">{email}</strong>
                {role !== 'member' && `, as ${role}`}
                {invitedBy !== user?.email && (
                  <span className="block text-[0.81rem] text-quiet">
                    Invited by {invitedBy ?? 'somebody who left'}
                  </span>
                )}
              </div>
              <State invitation={invitation} />
              {can_manage && (
                <>
                  <button
                    type="button"
                    aria-label={`New link for ${email}`}
                    disabled={renew.isPending}
                    onClick={() => renew.mutate(id, { onSuccess: onNewLink })}
                    className={`text-brand ${LINK}`}
                  >
                    New link
                  </button>
                  <button
                    type="button"
                    aria-label={`Cancel the invitation of ${email}`}
                    onClick={() => {
                      cancel.reset()
                      setCanceling(invitation)
                    }}
                    className={`text-quiet hover:text-danger ${LINK}`}
                  >
                    Cancel
                  </button>
                </>
              )}
            </li>
          )
        })}
      </ul>
      {canceling && (
        <Confirm
          title="Cancel this invitation?"
          action="Cancel the invitation"
          isDangerous
          isBusy={cancel.isPending}
          error={cancel.error}
          onConfirm={() =>
            cancel.mutate(canceling.id, {
              onSuccess: () => {
                onCanceled(canceling.email)
                setCanceling(null)
              },
            })
          }
          onClose={() => setCanceling(null)}
        >
          <p className="wrap-anywhere">
            The link for <strong>{canceling.email}</strong> stops working at once.
          </p>
        </Confirm>
      )}
    </section>
  )
}

function State({ invitation: { state, expires_at } }: { invitation: Invitation }) {
  if (state === 'open') {
    return <span className="text-sm text-quiet">Until {dayOf(expires_at)}</span>
  }
  return (
    <strong className="text-sm font-semibold text-danger">
      {state === 'locked' ? 'Locked, 5 wrong IDs' : 'Expired'}
    </strong>
  )
}
