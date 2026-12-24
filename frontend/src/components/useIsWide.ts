import { useSyncExternalStore } from 'react'

const wide = window.matchMedia('(min-width: 80rem)') // the same as `xl:` in class names

function subscribe(onChange: () => void) {
  wide.addEventListener('change', onChange)
  return () => wide.removeEventListener('change', onChange)
}

/** Is there space for a second column next to the page? */
export const useIsWide = () => useSyncExternalStore(subscribe, () => wide.matches)
