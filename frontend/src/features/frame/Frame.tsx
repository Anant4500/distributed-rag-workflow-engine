import { useRef, useState } from 'react'
import { Outlet, ScrollRestoration, useLocation, useMatch } from 'react-router'

import { APP_NAME } from '../../brand'
import { useAuth } from '../auth/AuthContext'
import { useOrganizations } from '../organizations/queries'
import { FrameContext } from './context'
import { MenuDrawer } from './MenuDrawer'
import { Sidebar } from './Sidebar'

/**
 * The colored menu next to every page, in the color of the current organization. Pages that belong
 * to no organization are slate grey. The address holds the current organization, so links, reloads
 * and browser tabs all just work.
 */
export function Frame() {
  const { status } = useAuth()
  const { data: organizations, isPending } = useOrganizations()
  const { organizationId } = useMatch('/organizations/:organizationId/*')?.params ?? {}
  const organization = organizations?.find((item) => item.id === organizationId)

  // On a phone, the menu belongs to the page where it was opened. So it closes with every link.
  const { key } = useLocation()
  const main = useRef<HTMLElement>(null)
  const [menuOpenAt, setMenuOpenAt] = useState<string | null>(null)

  // Without this, the menu would be grey for a moment before it gets the color of the organization.
  if (organizationId && (status === 'loading' || (status === 'signed-in' && isPending))) {
    return <p className="appears-late p-6 text-quiet">Loading…</p>
  }

  return (
    <FrameContext
      value={{ name: organization?.name ?? APP_NAME, openMenu: () => setMenuOpenAt(key) }}
    >
      <div
        data-color={organization?.color ?? 'slate'}
        className="min-h-dvh bg-white text-ink lg:grid lg:grid-cols-[18rem_minmax(0,1fr)]"
      >
        {/* For the keyboard: otherwise every page begins with all links of the menu. */}
        <button
          type="button"
          onClick={() => main.current?.focus()}
          className="sr-only focus-visible:not-sr-only focus-visible:fixed focus-visible:top-3 focus-visible:left-3 focus-visible:z-20 focus-visible:rounded-xl focus-visible:bg-white focus-visible:px-4 focus-visible:py-2.5 focus-visible:font-semibold focus-visible:text-brand focus-visible:outline-2 focus-visible:outline-brand"
        >
          Skip the menu
        </button>
        <div className="sticky top-0 hidden h-dvh lg:block">
          <Sidebar organization={organization} />
        </div>
        {/* It covers the last pixel of the menu. Otherwise some zoom levels show a line between the two. */}
        <main
          ref={main}
          tabIndex={-1}
          className="relative min-w-0 bg-white outline-none lg:-ml-px"
        >
          <Outlet />
        </main>
        {/* A new page begins at the top, and going back leads to where somebody was. */}
        <ScrollRestoration />
        {menuOpenAt === key && (
          <MenuDrawer onClose={() => setMenuOpenAt(null)}>
            <Sidebar organization={organization} />
          </MenuDrawer>
        )}
      </div>
    </FrameContext>
  )
}
