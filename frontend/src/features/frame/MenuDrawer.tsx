import type { ReactNode } from 'react'

import { Modal } from '../../components/Modal'

/** The menu on a phone. It covers most of the page. */
export function MenuDrawer({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  return (
    <Modal
      label="Menu"
      onClose={onClose}
      className="h-dvh max-h-none w-86 max-w-[88vw] motion-safe:slides-in"
    >
      {children}
      <button
        type="button"
        onClick={onClose}
        className="sr-only focus-visible:not-sr-only focus-visible:absolute focus-visible:right-3 focus-visible:bottom-3 focus-visible:rounded-xl focus-visible:bg-white focus-visible:px-4 focus-visible:py-2.5 focus-visible:font-semibold focus-visible:text-brand"
      >
        Close the menu
      </button>
    </Modal>
  )
}
