import type { ReactNode } from 'react'
import { Link } from 'react-router'

import { Icon } from '../../components/Icon'
import { usePageTitle } from '../../components/usePageTitle'
import { useFrame } from './context'

const CORNER =
  'grid size-10 shrink-0 cursor-pointer place-items-center rounded-xl hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-white'

/** One page inside the frame: its title at the top, and the content below. */
export function Page({
  title,
  phoneTitle = title,
  actions,
  backTo,
  fillsScreen = false,
  children,
}: {
  /** Without a title, the page has its own heading in the content. */
  title?: string
  /** A phone also shows the name of the organization, so there can be less space. */
  phoneTitle?: string
  /** `ActionButton` and `ActionLink` */
  actions?: ReactNode
  /** Leads back to the list, if this shows one part of it instead of the list. */
  backTo?: string
  /** Exactly as high as the window. Only parts of the content scroll. */
  fillsScreen?: boolean
  children: ReactNode
}) {
  const { name, openMenu } = useFrame()
  const Title = title ? 'h1' : 'p'
  usePageTitle(title ?? phoneTitle, name)
  return (
    <div className={fillsScreen ? 'flex h-dvh flex-col' : ''}>
      <header
        className={`sticky top-0 z-10 flex h-19 shrink-0 items-center gap-2 bg-brand px-4 text-white lg:static lg:bg-white lg:pr-7.5 lg:pl-11 lg:text-ink ${title ? '' : 'lg:hidden'}`}
      >
        {backTo ? (
          <Link
            to={backTo}
            aria-label="Back"
            className={`${CORNER} lg:-ml-3 lg:hover:bg-brand-tint lg:focus-visible:outline-brand`}
          >
            <Icon name="back" />
          </Link>
        ) : (
          <button
            type="button"
            aria-label="Open the menu"
            onClick={openMenu}
            className={`${CORNER} lg:hidden`}
          >
            <Icon name="menu" />
          </button>
        )}
        <div className="min-w-0 grow">
          <p className="truncate font-display text-lg leading-tight font-bold lg:hidden">{name}</p>
          <Title className="truncate text-[0.8rem] text-white/95 lg:font-display lg:text-[1.75rem] lg:leading-normal lg:font-bold lg:tracking-[-0.015em] lg:text-ink">
            <span className="lg:hidden">{phoneTitle}</span>
            <span className="max-lg:hidden">{title}</span>
          </Title>
        </div>
        {actions && <div className="flex shrink-0 gap-2.5">{actions}</div>}
      </header>
      <div
        className={`px-4.5 lg:pr-7.5 lg:pb-7.5 lg:pl-11 ${fillsScreen ? 'flex min-h-0 grow flex-col pb-4' : 'pt-5.5 pb-8 lg:pt-0'}`}
      >
        {children}
      </div>
    </div>
  )
}
