import { useMatch } from 'react-router'

/**
 * True for pages that are exactly as high as the window (from tablet size on). Only parts of them
 * scroll, never the whole page. On a phone there is not enough room for that.
 */
export function useFillsScreen(): boolean {
  return useMatch('/organizations/:organizationId/chat/:conversationId?') !== null
}
