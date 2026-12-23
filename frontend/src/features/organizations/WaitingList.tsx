import { useState } from 'react'

import { Button, Card, ErrorNote } from '../../components/ui'
import { useJoiningActions, useWaiting } from './joining'

/** People who asked to join, for owners and admins. Hidden while nobody is waiting. */
export function WaitingList({ organizationId }: { organizationId: string }) {
  const { data: people, error } = useWaiting(organizationId)
  const { decide } = useJoiningActions(organizationId)
  const [chosen, setChosen] = useState<string[]>([])

  if (error) return <ErrorNote>{error.message}</ErrorNote>
  if (!people?.length && !decide.error) return null

  // Somebody else may have decided some of them in the meantime.
  const ids = (people ?? []).map((person) => person.id).filter((id) => chosen.includes(id))
  const everybody = ids.length === people?.length

  function send(accept: boolean) {
    const count = ids.length === 1 ? '1 person' : `${ids.length} people`
    if (!accept && !window.confirm(`Reject ${count}?`)) return
    decide.mutate({ request_ids: ids, accept }, { onSuccess: () => setChosen([]) })
  }

  return (
    <Card>
      <h2 className="text-lg font-semibold">Waiting for approval ({people?.length ?? 0})</h2>
      <p className="mt-1 text-sm text-slate-600">
        They know the organization ID. The app does not check who an email address belongs to, so
        accept only people you expect.
      </p>
      <label className="mt-3 flex w-fit items-center gap-3 text-sm text-slate-600">
        <input
          type="checkbox"
          checked={everybody}
          onChange={() => setChosen(everybody ? [] : (people ?? []).map((person) => person.id))}
        />
        Select all
      </label>
      <ul className="mt-1 divide-y divide-slate-100">
        {people?.map((person) => (
          <li key={person.id}>
            <label className="flex items-center gap-3 py-3 text-sm">
              <input
                type="checkbox"
                checked={chosen.includes(person.id)}
                onChange={(event) =>
                  setChosen(
                    event.target.checked
                      ? [...chosen, person.id]
                      : chosen.filter((id) => id !== person.id),
                  )
                }
              />
              <span className="min-w-0 grow break-words">
                {person.name && <span className="font-medium">{person.name} </span>}
                <span className="text-slate-500">{person.email}</span>
              </span>
              <span className="text-slate-500">
                {new Date(person.created_at).toLocaleDateString()}
              </span>
            </label>
          </li>
        ))}
      </ul>
      {decide.error && <ErrorNote>{decide.error.message}</ErrorNote>}
      <div className="mt-3 flex gap-3">
        <Button disabled={!ids.length || decide.isPending} onClick={() => send(true)}>
          Accept
        </Button>
        <button
          type="button"
          className="px-2 text-sm text-red-700 hover:underline disabled:opacity-50"
          disabled={!ids.length || decide.isPending}
          onClick={() => send(false)}
        >
          Reject
        </button>
      </div>
    </Card>
  )
}
