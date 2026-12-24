import { type ReactNode, useLayoutEffect, useRef } from 'react'

import { Icon } from './Icon'

/** Something on top of the page. A tap next to it or Escape closes it. */
export function Modal({
  label,
  onClose,
  className,
  children,
}: {
  label: string
  onClose: () => void
  className: string
  children: ReactNode
}) {
  const dialog = useRef<HTMLDialogElement>(null)

  // `showModal` keeps the keyboard inside until it is closed.
  useLayoutEffect(() => {
    const element = dialog.current
    element?.showModal()
    element?.querySelector<HTMLElement>('[data-autofocus]')?.focus()
    return () => element?.close()
  }, [])

  return (
    <dialog
      ref={dialog}
      aria-label={label}
      onCancel={onClose}
      onClick={(event) => {
        // The content fills the dialog, so only a click outside of it hits the dialog itself.
        if (event.target === event.currentTarget) onClose()
      }}
      className={`backdrop:bg-ink/55 ${className}`}
    >
      {children}
    </dialog>
  )
}

/** Comes from below, where a thumb reaches it. For what stands next to the page on a wide screen. */
export function Sheet({
  title,
  onClose,
  children,
}: {
  title: string
  onClose: () => void
  children: ReactNode
}) {
  return (
    <Modal
      label={title}
      onClose={onClose}
      className="mx-auto mt-auto max-h-[80dvh] w-full max-w-160 quiet-scrollbar rounded-t-3xl bg-white text-ink motion-safe:slides-up"
    >
      <div className="px-5.5 pt-5.5 pb-8">
        <div className="mb-4 flex items-center justify-between gap-3">
          <h2 className="font-display text-xl font-bold">{title}</h2>
          <button
            type="button"
            aria-label="Close"
            onClick={onClose}
            className="-m-2.5 grid size-10 cursor-pointer place-items-center rounded-xl hover:bg-brand-tint focus-visible:outline-2 focus-visible:outline-brand"
          >
            <Icon name="close" />
          </button>
        </div>
        {children}
      </div>
    </Modal>
  )
}
