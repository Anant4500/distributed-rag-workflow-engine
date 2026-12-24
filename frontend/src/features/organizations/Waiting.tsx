import { useState } from 'react'

import { buttonLook } from '../../components/buttonLook'
import { Choice } from '../../components/Choice'
import { Confirm } from '../../components/Confirm'
import { dayOf } from '../../components/dates'
import { Problem } from '../../components/fields'
import { PART, people as peopleText } from './headings'
import { useJoining, useJoiningActions, useWaiting } from './joining'

/** People who asked to join, for owners and admins. Hidden while nobody is waiting. */
export function Waiting({ organizationId }: { organizationId: string }) {
  const { data: people, error } = useWaiting(organizationId)
  const { data: joining } = useJoining(organizationId)
  const { decide } = useJoiningActions(organizationId)
  const [chosen, setChosen] = useState<string[]>([])
  const [isRejecting, setIsRejecting] = useState(false)

  if (error) return <Problem>{error.message}</Problem>
  if (!people?.length) return decide.error && <Problem>{decide.error.message}</Problem>

  // Somebody else may have decided some of them in the meantime.
  const ids = people.map((person) => person.id).filter((id) => chosen.includes(id))
  const isAll = ids.length === people.length

  const send = (accept: boolean) =>
    decide.mutate(
      { request_ids: ids, accept },
      {
        onSuccess: () => {
          setChosen([])
          setIsRejecting(false)
        },
      },
    )

  return (
    <section data-panel className="rounded-[1.125rem] bg-brand-tint px-4.5 py-4.25 md:px-5 md:py-4.5">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className={PART}>
          {peopleText(people.length)} {people.length === 1 ? 'wants' : 'want'} to join
        </h2>
        {people.length > 1 && (
          <button
            type="button"
            onClick={() => setChosen(isAll ? [] : people.map((person) => person.id))}
            className="shrink-0 cursor-pointer rounded-sm text-sm font-semibold text-brand hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
          >
            {isAll ? 'Select nobody' : 'Select all'}
          </button>
        )}
      </div>
      <p className="mt-1 mb-1.5 text-[0.86rem] leading-normal text-pretty text-quiet">
        {joining && !joining.can_send_emails
          ? 'They know the organization ID. The app cannot check who an email address belongs to, so accept only people you expect.'
          : 'They know the organization ID and have confirmed their email address. Accept only people you expect.'}
      </p>
      <ul>
        {people.map(({ id, name, email, created_at }) => (
          <li key={id}>
            <label className="flex min-h-11.5 cursor-pointer items-center gap-3.25 py-1.5 text-[0.9rem]">
              <Choice
                type="checkbox"
                checked={chosen.includes(id)}
                onChange={(event) =>
                  setChosen(event.target.checked ? [...chosen, id] : chosen.filter((it) => it !== id))
                }
              />
              <span className="min-w-0 grow leading-snug wrap-anywhere">
                {name && <strong className="font-semibold">{name} </strong>}
                <span className="text-[0.84rem] text-quiet max-md:block">{email}</span>
              </span>
              <span className="shrink-0 text-[0.84rem] text-quiet">{dayOf(created_at)}</span>
            </label>
          </li>
        ))}
      </ul>
      {decide.error && !isRejecting && (
        <div className="mt-2">
          <Problem>{decide.error.message}</Problem>
        </div>
      )}
      <div className="mt-2 flex gap-2.5">
        <button
          type="button"
          disabled={!ids.length || decide.isPending}
          onClick={() => send(true)}
          className={buttonLook('main')}
        >
          {ids.length ? `Accept ${peopleText(ids.length)}` : 'Accept'}
        </button>
        <button
          type="button"
          disabled={!ids.length || decide.isPending}
          onClick={() => {
            decide.reset()
            setIsRejecting(true)
          }}
          className={buttonLook('danger')}
        >
          Reject
        </button>
      </div>
      {isRejecting && ids.length > 0 && (
        <Confirm
          title={`Reject ${peopleText(ids.length)}?`}
          action="Reject"
          isDangerous
          isBusy={decide.isPending}
          error={decide.error}
          onConfirm={() => send(false)}
          onClose={() => setIsRejecting(false)}
        >
          <p>They see that they were rejected. They can ask again after one day.</p>
        </Confirm>
      )}
    </section>
  )
}
