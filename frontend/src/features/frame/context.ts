import { createContext, useContext } from 'react'

/** What a page shows on a phone, where the menu is closed: its organization, and a button for the menu. */
export const FrameContext = createContext<{ name: string; openMenu: () => void } | null>(null)

export function useFrame() {
  const frame = useContext(FrameContext)
  if (!frame) throw new Error('useFrame must be used inside <Frame>')
  return frame
}
