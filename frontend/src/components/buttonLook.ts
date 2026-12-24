const LOOKS = {
  main: 'bg-brand text-white hover:bg-brand-deep',
  // White inside a colored panel, and colored on a white page.
  light: 'bg-brand-tint text-brand hover:bg-brand/15 in-data-panel:bg-white in-data-panel:hover:bg-brand/10',
  danger:
    'bg-danger-tint text-danger hover:bg-danger/15 in-data-panel:bg-white in-data-panel:hover:bg-danger-tint',
  // In a dialog, which is always white.
  cancel: 'bg-brand-tint text-brand hover:bg-brand/15',
  delete: 'bg-danger text-white hover:bg-danger-deep',
}

/** Class names for buttons, and for links that look like one. */
export const buttonLook = (look: keyof typeof LOOKS) =>
  `flex h-10.5 cursor-pointer items-center justify-center gap-2 rounded-xl px-5 text-[0.9rem] font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand disabled:cursor-default disabled:opacity-60 ${LOOKS[look]}`
