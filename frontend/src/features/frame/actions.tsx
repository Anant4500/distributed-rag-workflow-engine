import type { ComponentProps } from 'react'
import { Link } from 'react-router'

import { Icon, type IconName } from '../../components/Icon'

type Look = {
  icon: IconName
  label: string
  /** The most important one of a page. */
  isMain?: boolean
  /** What it opens is open now. */
  isOn?: boolean
}

/** At the top right of a page. On a phone, there is only space for the icon. */
function look({ isMain, isOn }: Look) {
  const color = isMain
    ? 'lg:bg-brand lg:text-white lg:hover:bg-brand-deep'
    : isOn
      ? 'lg:bg-white lg:text-brand lg:inset-ring-[1.5px] lg:inset-ring-brand'
      : 'lg:bg-brand-tint lg:text-brand lg:hover:bg-brand/15'
  return `flex h-10 cursor-pointer items-center justify-center gap-1.75 rounded-xl text-sm font-semibold max-lg:w-10 max-lg:bg-white/16 max-lg:text-white max-lg:hover:bg-white/25 lg:pr-4 lg:pl-3 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white lg:focus-visible:outline-brand ${color}`
}

function Content({ icon, label }: Look) {
  return (
    <>
      <Icon name={icon} />
      <span className="max-lg:sr-only">{label}</span>
    </>
  )
}

export function ActionButton({
  icon,
  label,
  isMain,
  isOn,
  ...props
}: Look & Omit<ComponentProps<'button'>, 'className' | 'children'>) {
  const own: Look = { icon, label, isMain, isOn }
  return (
    <button type="button" className={look(own)} {...props}>
      <Content {...own} />
    </button>
  )
}

export function ActionLink({
  icon,
  label,
  isMain,
  isOn,
  ...props
}: Look & Omit<ComponentProps<typeof Link>, 'className' | 'children'>) {
  const own: Look = { icon, label, isMain, isOn }
  return (
    <Link className={look(own)} {...props}>
      <Content {...own} />
    </Link>
  )
}
