import { NavLink } from 'react-router'

import { dayOf } from '../../components/dates'
import { Problem } from '../../components/fields'
import { runTitle } from './labels'
import { type Run, useRuns } from './queries'

/** Your workflows in this organization. */
export function RunList({
  organizationId,
  onChoose,
}: {
  organizationId: string
  onChoose: () => void
}) {
  const { data: runs, error } = useRuns(organizationId)
  return (
    <nav aria-label="Your workflows" className="-mx-2.5 text-[0.9rem]">
      <p className="mb-2 px-3 text-[0.84rem] text-quiet">Only you can see them.</p>
      {error && <Problem>{error.message}</Problem>}
      {runs?.length === 0 && <p className="px-3 text-quiet">There are none yet.</p>}
      <ul>
        {runs?.map((run) => (
          <li key={run.id}>
            <NavLink
              to={`/organizations/${organizationId}/workflows/${run.id}`}
              title={runTitle(run)}
              onClick={onChoose}
              className="block rounded-[0.69rem] px-3 py-2.25 hover:bg-white focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand aria-[current]:bg-white aria-[current]:font-semibold in-[dialog]:hover:bg-brand-tint in-[dialog]:aria-[current]:bg-brand-tint"
            >
              <span className="block truncate">{runTitle(run)}</span>
              <span className="block text-[0.81rem] font-normal text-quiet">
                <State run={run} />
                {dayOf(run.created_at)}
              </span>
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  )
}

function State({ run }: { run: Run }) {
  if (run.status === 'succeeded') return null
  if (run.status === 'failed') return <strong className="font-semibold text-danger">Failed, </strong>
  return (
    <strong className="font-semibold text-brand">
      {run.status === 'queued' ? 'Waiting, ' : 'Running, '}
    </strong>
  )
}
