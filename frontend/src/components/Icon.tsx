import type { ReactNode } from 'react'

const ICONS = {
  again: <path d="M19 12a7 7 0 1 1-2.2-5.1M19 4v4h-4" />,
  account: (
    <>
      <circle cx="12" cy="8.2" r="3.7" />
      <path d="M4.8 20c.6-3.9 3.5-6 7.2-6s6.6 2.1 7.2 6" />
    </>
  ),
  analytics: <path d="M4 20V11M9.5 20V5M15 20v-6M20.5 20V8" />,
  back: <path d="M15 5l-7 7 7 7" />,
  chat: (
    <path d="M4 5.5A1.5 1.5 0 0 1 5.5 4h13A1.5 1.5 0 0 1 20 5.5v9a1.5 1.5 0 0 1-1.5 1.5H11l-4.5 4v-4h-1A1.5 1.5 0 0 1 4 14.5zM8 8.5h8M8 12h5" />
  ),
  check: <path d="M5 12.5l4.5 4.5L19 7.5" />,
  clock: (
    <>
      <circle cx="12" cy="12" r="8.3" />
      <path d="M12 7.5V12l3 2" />
    </>
  ),
  close: <path d="M6 6l12 12M18 6L6 18" />,
  compare: (
    <>
      <rect x="3.5" y="5" width="7" height="14" rx="1.3" />
      <rect x="13.5" y="5" width="7" height="14" rx="1.3" />
    </>
  ),
  copy: (
    <>
      <rect x="8" y="8" width="12" height="12" rx="2" />
      <path d="M16 8V5.5A1.5 1.5 0 0 0 14.5 4h-9A1.5 1.5 0 0 0 4 5.5v9A1.5 1.5 0 0 0 5.5 16H8" />
    </>
  ),
  documents: (
    <path d="M13.5 3H7a1.5 1.5 0 0 0-1.5 1.5v15A1.5 1.5 0 0 0 7 21h10a1.5 1.5 0 0 0 1.5-1.5V8zM13.5 3v5h5M9 13h6M9 16.5h4" />
  ),
  download: <path d="M12 4v12M7 11l5 5 5-5M4 15v3.5A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5V15" />,
  history: <path d="M4 6h16M4 12h16M4 18h10" />,
  invite: (
    <>
      <circle cx="10" cy="8" r="3.3" />
      <path d="M4 19.5c.4-3.4 2.8-5.3 6-5.3 1.7 0 3.2.5 4.3 1.5M18.5 14v6M15.5 17h6" />
    </>
  ),
  leave: (
    <path d="M14 4H6.5A1.5 1.5 0 0 0 5 5.5v13A1.5 1.5 0 0 0 6.5 20H14M10 12h10M16.5 8.5L20 12l-3.5 3.5" />
  ),
  mail: (
    <>
      <rect x="3.5" y="5.5" width="17" height="13" rx="1.8" />
      <path d="M4 7l8 6 8-6" />
    </>
  ),
  members: (
    <>
      <circle cx="9" cy="8" r="3.3" />
      <path d="M3 19.5c.4-3.4 2.8-5.3 6-5.3s5.6 1.9 6 5.3M15.5 5a3.2 3.2 0 0 1 0 6.2M17.5 14.7c2 .6 3.3 2.3 3.5 4.8" />
    </>
  ),
  menu: <path d="M4 7h16M4 12h16M4 17h16" />,
  nothing: (
    <>
      <circle cx="10.5" cy="10.5" r="6.5" />
      <path d="M15.5 15.5L20 20M8.3 8.3l4.4 4.4M12.7 8.3l-4.4 4.4" />
    </>
  ),
  organizations: (
    <path d="M4 20V6.5A1.5 1.5 0 0 1 5.5 5h6A1.5 1.5 0 0 1 13 6.5V20M13 10h5.5a1.5 1.5 0 0 1 1.5 1.5V20M2.5 20h19M7.5 9h2M7.5 12.5h2M7.5 16h2M16 14h1M16 17h1" />
  ),
  overview: (
    <>
      <rect x="3" y="3" width="7" height="9" rx="1.5" />
      <rect x="14" y="3" width="7" height="5" rx="1.5" />
      <rect x="14" y="12" width="7" height="9" rx="1.5" />
      <rect x="3" y="16" width="7" height="5" rx="1.5" />
    </>
  ),
  pencil: <path d="M4 20h4L19 9l-4-4L4 16v4zM13 7l4 4" />,
  plus: <path d="M12 5v14M5 12h14" />,
  reason: (
    <>
      <circle cx="5.5" cy="18" r="2" />
      <circle cx="12" cy="11" r="2" />
      <circle cx="18.5" cy="5.5" r="2" />
      <path d="M7 16.5l3.5-3.8M13.6 9.7l3.3-2.8" />
    </>
  ),
  report: (
    <path d="M13.5 3H7a1.5 1.5 0 0 0-1.5 1.5v15A1.5 1.5 0 0 0 7 21h10a1.5 1.5 0 0 0 1.5-1.5V8zM13.5 3v5h5M9 17.5v-3M12 17.5V12M15 17.5v-2" />
  ),
  down: <path d="M7 10l5 5 5-5" />,
  search: (
    <>
      <circle cx="10.5" cy="10.5" r="6.5" />
      <path d="M15.5 15.5L20 20" />
    </>
  ),
  send: <path d="M12 19V5M6 11l6-6 6 6" />,
  shield: <path d="M12 3l7 2.5v6c0 4.5-3 7.7-7 9.5-4-1.8-7-5-7-9.5v-6z" />,
  spin: <path d="M12 4a8 8 0 1 1-7.4 5" />,
  status: <path d="M3 12h4l2.5-6 4.5 12 2.5-6H21" />,
  summarize: <path d="M4 6h16M4 11h16M4 16h9" />,
  trash: <path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6" />,
  upload: <path d="M12 16V4M7 9l5-5 5 5M4 15v3.5A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5V15" />,
  warning: <path d="M12 4l9 16H3zM12 10v4.5M12 17.3v.2" />,
  workflows: (
    <>
      <rect x="3" y="4" width="6" height="5" rx="1.3" />
      <rect x="15" y="9.5" width="6" height="5" rx="1.3" />
      <rect x="3" y="15" width="6" height="5" rx="1.3" />
      <path d="M9 6.5h2.5a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H9M12.5 12H15" />
    </>
  ),
} satisfies Record<string, ReactNode>

export type IconName = keyof typeof ICONS

/** Only a decoration. What it means must also be written next to it. */
export function Icon({ name, className = 'size-5' }: { name: IconName; className?: string }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {ICONS[name]}
    </svg>
  )
}
