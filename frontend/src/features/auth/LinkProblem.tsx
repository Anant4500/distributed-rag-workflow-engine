import type { ReactNode } from 'react'
import { Link } from 'react-router'

import { Icon } from '../../components/Icon'
import { Entrance } from './Entrance'

const WAY_ON =
  'flex h-13.5 items-center justify-center rounded-[0.94rem] font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'

/** A page for a link that cannot be used. It is slate grey, because it belongs to nobody. */
export function LinkProblem({
  title,
  children,
  wayOut,
}: {
  title: string
  children: ReactNode
  /** What helps, if there is something. */
  wayOut?: { to: string; label: string }
}) {
  return (
    <Entrance color="slate" side={<div className="h-5.5" />}>
      <span className="mt-4 grid size-15.5 place-items-center rounded-[1.2rem] bg-brand-tint text-brand">
        <Icon name="shield" className="size-7.5" />
      </span>
      <h1 className="mt-4.5 font-display text-[1.7rem] leading-tight font-bold tracking-[-0.018em] lg:text-[2.1rem]">
        {title}
      </h1>
      <p className="mt-2 mb-7 text-pretty text-quiet">{children}</p>
      <div className="space-y-3">
        {wayOut && (
          <Link to={wayOut.to} className={`bg-brand text-white hover:bg-brand-deep ${WAY_ON}`}>
            {wayOut.label}
          </Link>
        )}
        <Link to="/" className={`bg-brand-tint text-brand hover:bg-brand hover:text-white ${WAY_ON}`}>
          Go to the start page
        </Link>
      </div>
    </Entrance>
  )
}
