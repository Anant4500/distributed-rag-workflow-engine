import { useEffect } from 'react'

import { APP_NAME } from '../brand'

/** The title in the tab of the browser, such as "Documents – Larkfield". */
export function usePageTitle(...parts: (string | undefined)[]) {
  const title = parts.filter(Boolean).join(' – ')
  useEffect(() => {
    document.title = title || APP_NAME
    return () => {
      document.title = APP_NAME
    }
  }, [title])
}
