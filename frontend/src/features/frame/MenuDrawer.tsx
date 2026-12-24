import { type ReactNode, useLayoutEffect, useRef } from 'react'

/** The menu on a phone. It covers most of the page, and a tap next to it closes it. */
export function MenuDrawer({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null)

  // `showModal` keeps the keyboard inside the menu until it is closed, also with Escape.
  useLayoutEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => element?.close()
  }, [])

  return (
    <dialog
      ref={dialog}
      aria-label="Menu"
      onCancel={onClose}
      onClick={(event) => {
        // The menu fills the dialog, so only a click outside of it hits the dialog itself.
        if (event.target === event.currentTarget) onClose()
      }}
      className="h-dvh max-h-none w-86 max-w-[88vw] backdrop:bg-ink/55 motion-safe:slides-in"
    >
      {children}
      <button
        type="button"
        onClick={onClose}
        className="sr-only focus-visible:not-sr-only focus-visible:absolute focus-visible:right-3 focus-visible:bottom-3 focus-visible:rounded-xl focus-visible:bg-white focus-visible:px-4 focus-visible:py-2.5 focus-visible:font-semibold focus-visible:text-brand"
      >
        Close the menu
      </button>
    </dialog>
  )
}
