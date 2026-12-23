import { useState } from 'react'
import { NavLink } from 'react-router'

import { RUN_STATUS, runTitle } from './labels'
import { useRuns } from './queries'

const row = (isActive: boolean) =>
  `block rounded-lg px-3 py-2 ${isActive ? 'bg-slate-200 font-medium' : 'text-slate-600 hover:bg-slate-100'}`

/** Your workflows in this organization. On a phone, the list is closed until you open it. */
export function RunList({ organizationId }: { organizationId: string }) {
  const { data: runs } = useRuns(organizationId)
  const [isOpen, setIsOpen] = useState(false) // only matters on a phone
  const base = `/organizations/${organizationId}/workflows`
  return (
    <nav aria-label="Your workflows" className="space-y-1 text-sm">
      <NavLink
        to={base}
        end
        className={({ isActive }) => row(isActive)}
        onClick={() => setIsOpen(false)}
      >
        + New workflow
      </NavLink>
      {runs && runs.length > 0 && (
        <button
          type="button"
          aria-expanded={isOpen}
          aria-controls="run-list"
          className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-left md:hidden"
          onClick={() => setIsOpen(!isOpen)}
        >
          {isOpen ? 'Hide your workflows' : `Show your workflows (${runs.length})`}
        </button>
      )}
      <ul id="run-list" className={`space-y-1 md:block ${isOpen ? '' : 'hidden'}`}>
        {runs?.map((run) => (
          <li key={run.id}>
            <NavLink
              to={`${base}/${run.id}`}
              title={runTitle(run)}
              className={({ isActive }) => row(isActive)}
              onClick={() => setIsOpen(false)}
            >
              <span className="block truncate">{runTitle(run)}</span>
              <span className="block text-xs font-normal text-slate-500">
                {run.status !== 'succeeded' && `${RUN_STATUS[run.status].label} · `}
                {new Date(run.created_at).toLocaleString(undefined, {
                  dateStyle: 'medium',
                  timeStyle: 'short',
                })}
              </span>
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  )
}
