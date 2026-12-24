import type { IconName } from '../../components/Icon'
import type { Document } from './queries'

export const STATUS: Record<
  Document['status'],
  { label: string; icon: IconName; style: string }
> = {
  uploaded: { label: 'Waiting', icon: 'clock', style: 'font-medium' },
  processing: { label: 'Processing', icon: 'spin', style: 'font-semibold text-brand' },
  ready: { label: 'Ready', icon: 'check', style: 'font-medium' },
  failed: { label: 'Failed', icon: 'close', style: 'font-semibold text-danger' },
}

/** Is there something to say about it, see `DocumentNote`? */
export const hasNote = (document: Document) =>
  document.error !== null || (document.can_manage && document.is_outdated)
