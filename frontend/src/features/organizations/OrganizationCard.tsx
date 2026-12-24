import { Link } from 'react-router'

import { initial } from '../../components/initial'
import { ROLE_TEXTS } from './headings'
import { isAtLeast } from './roles'
import { useWaiting } from './joining'
import type { Organization } from './queries'

/** A large tile in the color of the organization, which leads to it. */
export function OrganizationCard({ organization }: { organization: Organization }) {
  const { id, name, color, my_role } = organization
  return (
    <Link
      to={`/organizations/${id}`}
      data-color={color}
      className="flex min-h-31.5 flex-col rounded-[1.375rem] bg-brand px-4.5 py-4 text-white transition-transform hover:scale-101 focus-visible:outline-3 focus-visible:outline-offset-3 focus-visible:outline-brand md:min-h-45.5 md:px-5.5 md:py-5"
    >
      <span className="mb-3 flex items-start justify-between gap-3">
        <span
          aria-hidden="true"
          className="grid size-9 place-items-center rounded-[0.69rem] bg-white font-display font-bold text-brand md:size-11.5 md:rounded-[0.81rem] md:text-xl"
        >
          {initial(name)}
        </span>
        {isAtLeast(my_role, 'admin') && <WaitingCount organizationId={id} />}
      </span>
      <strong className="mt-auto line-clamp-3 font-display text-[1.19rem] leading-[1.15] font-bold tracking-[-0.01em] wrap-anywhere md:text-[1.44rem]">
        {name}
      </strong>
      <span className="mt-0.75 text-[0.84rem] text-white/90 md:text-[0.9rem]">
        {ROLE_TEXTS[my_role]}
      </span>
    </Link>
  )
}

function WaitingCount({ organizationId }: { organizationId: string }) {
  const { data: people } = useWaiting(organizationId)
  if (!people?.length) return null
  return (
    <span className="rounded-[0.56rem] bg-brand-deep px-2.75 py-1 text-[0.84rem] font-semibold">
      {people.length} waiting
    </span>
  )
}
