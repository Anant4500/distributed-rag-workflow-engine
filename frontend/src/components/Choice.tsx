import type { ComponentProps } from 'react'

import { Icon } from './Icon'

/** A box or, if only one can be chosen, a circle with a check mark in the color of the page. */
export function Choice({
  type,
  ...props
}: { type: 'checkbox' | 'radio' } & Omit<ComponentProps<'input'>, 'type' | 'className'>) {
  return (
    <span className="relative grid size-5 shrink-0 place-items-center">
      <input
        type={type}
        className={`peer size-5 cursor-pointer appearance-none border-[1.5px] border-quiet/60 bg-white checked:border-brand checked:bg-brand focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand disabled:cursor-default disabled:border-quiet/30 ${type === 'radio' ? 'rounded-full' : 'rounded-md'}`}
        {...props}
      />
      <Icon
        name="check"
        className="pointer-events-none absolute hidden size-4 stroke-3 text-white peer-checked:block"
      />
    </span>
  )
}
