import type { ReactNode } from 'react'

import { buttonLook } from './buttonLook'
import { Problem } from './fields'
import { Modal } from './Modal'

/** Asks before something is done. `error` is what went wrong when it was tried. */
export function Confirm({
  title,
  action,
  isDangerous = false,
  isBusy,
  error,
  onConfirm,
  onClose,
  children,
}: {
  title: string
  /** What the button says, such as "Delete". */
  action: string
  isDangerous?: boolean
  isBusy: boolean
  error: Error | null
  onConfirm: () => void
  onClose: () => void
  children: ReactNode
}) {
  return (
    <Modal
      label={title}
      onClose={onClose}
      className="m-auto max-h-[90dvh] w-[calc(100%-2rem)] max-w-108 quiet-scrollbar rounded-3xl bg-white text-ink"
    >
      <div className="px-5.5 pt-6 pb-5.5 sm:px-6.5">
        <h2 className="font-display text-[1.3rem] leading-tight font-bold wrap-anywhere">{title}</h2>
        <div className="mt-3 space-y-2.5 text-[0.9rem] leading-relaxed text-ink/85">{children}</div>
        {error && (
          <div className="mt-4">
            <Problem>{error.message}</Problem>
          </div>
        )}
        <div className="mt-5 grid gap-2.5">
          <button
            type="button"
            disabled={isBusy}
            onClick={onConfirm}
            className={buttonLook(isDangerous ? 'delete' : 'main')}
          >
            {isBusy ? 'Please wait…' : action}
          </button>
          {/* It has the focus, so that Enter does nothing by accident. */}
          <button type="button" data-autofocus onClick={onClose} className={buttonLook('cancel')}>
            Cancel
          </button>
        </div>
      </div>
    </Modal>
  )
}
