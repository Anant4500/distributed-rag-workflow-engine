import type { ReactNode } from 'react'
import { Link, NavLink } from 'react-router'

import { APP_NAME } from '../../brand'
import type { Color } from '../../colors'
import { Icon, type IconName } from '../../components/Icon'
import { Logo } from '../../components/Logo'

/** The frame of all pages for people who are not in the app yet: a colored side and a white one. */
export function Entrance({
  color,
  side,
  note,
  children,
}: {
  color: Color | 'slate'
  /** What this page is about. On a phone, it is above the form. */
  side: ReactNode
  /** One sentence at the bottom, where there is enough space. */
  note?: { icon: IconName; text: string }
  children: ReactNode
}) {
  return (
    <div
      data-color={color}
      className="flex min-h-dvh flex-col bg-white wrap-anywhere text-ink lg:grid lg:grid-cols-[minmax(24rem,40.3%)_minmax(0,1fr)]"
    >
      <header className="flex flex-col bg-brand px-5 pt-5.5 text-white lg:pt-11 lg:pr-0 lg:pb-12 lg:pl-[clamp(2.5rem,5vw,4.5rem)]">
        <Link
          to="/"
          className="flex w-fit items-center gap-2.5 rounded-lg font-display text-lg font-bold focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-white lg:gap-3 lg:text-[1.375rem]"
        >
          <Logo className="size-7 lg:size-8.5" />
          {APP_NAME}
        </Link>
        {side}
        {note && (
          <p className="mt-auto hidden max-w-100 gap-3 pr-6 text-[0.9rem] text-white/90 lg:flex">
            <Icon name={note.icon} className="mt-px size-5 shrink-0" />
            {note.text}
          </p>
        )}
      </header>
      {/* It covers the last pixel of the side. Otherwise some zoom levels show a line between the two. */}
      <main className="relative -mt-px grid grow grid-cols-1 bg-white px-5 py-7 lg:mt-0 lg:-ml-px lg:place-items-center lg:px-10">
        <div className="w-full max-w-107 max-lg:mx-auto">{children}</div>
      </main>
    </div>
  )
}

/** The large words on the colored side. */
export function SideTitle({ children }: { children: ReactNode }) {
  return (
    <p className="font-display text-[2rem] leading-[1.07] font-bold tracking-[-0.022em] text-balance lg:pr-12 lg:text-[3.1rem]">
      {children}
    </p>
  )
}

const SHAPE =
  'relative flex h-12.5 items-center justify-center gap-3 font-semibold text-[0.97rem] lg:h-14.5 lg:justify-start lg:px-5.5 lg:text-lg'

/** Joined to the white page: below on a phone, and on the right on a computer. */
export const JOINED = `${SHAPE} bg-white font-bold text-brand max-lg:joins-below max-lg:[--join:0.94rem] lg:joins-right lg:[--join:1.1rem]`

/** "Sign in" and "Create account". `state` says where to go after that. */
export function EntranceTabs({ state }: { state: unknown }) {
  const tabs = [
    { to: '/login', icon: 'account', label: 'Sign in' },
    { to: '/register', icon: 'plus', label: 'Create account' },
  ] as const
  return (
    <nav aria-label="Sign in or create an account" className="grid grid-cols-2 lg:grid-cols-1 lg:gap-1.5">
      {tabs.map(({ to, icon, label }) => (
        <NavLink
          key={to}
          to={to}
          state={state}
          className={({ isActive }) =>
            isActive
              ? JOINED
              : `${SHAPE} rounded-2xl hover:bg-white/10 focus-visible:outline-2 focus-visible:-outline-offset-4 focus-visible:outline-white lg:rounded-r-none`
          }
        >
          <Icon name={icon} className="size-5.5 max-lg:hidden" />
          {label}
        </NavLink>
      ))}
    </nav>
  )
}
