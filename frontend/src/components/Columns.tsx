import type { ReactNode } from 'react'

/** The content of a page and, on a wide screen, a `SidePanel` next to it. */
export function Columns({ side, children }: { side: ReactNode; children: ReactNode }) {
  return (
    <div className="xl:grid xl:grid-cols-[minmax(0,1fr)_23.25rem] xl:items-start xl:gap-11">
      <div className="min-w-0">{children}</div>
      {side}
    </div>
  )
}

// The height of the window without the title of the page and the space below.
const FIXED = 'xl:sticky xl:top-7.5 xl:h-[calc(100dvh-6.625rem)] xl:overflow-y-auto quiet-scrollbar'
const AT_LEAST = 'xl:min-h-[calc(100dvh-6.625rem)]'

/** `stays`: it stays where it is while the page scrolls, and scrolls by itself. */
export function SidePanel({
  label,
  stays = false,
  children,
}: {
  label: string
  stays?: boolean
  children: ReactNode
}) {
  return (
    <aside
      data-panel
      aria-label={label}
      className={`flex flex-col rounded-[1.125rem] bg-brand-tint p-6 ${stays ? FIXED : AT_LEAST}`}
    >
      {children}
    </aside>
  )
}

