import { createContext, useContext } from 'react'

export type Upload = {
  id: number
  file: File
  /** Why it was not uploaded. Null while it waits or is being sent. */
  problem: string | null
}

export const UploadsContext = createContext<{
  uploads: Upload[]
  add: (files: File[]) => void
  dismiss: (id: number) => void
  /** Opens the window of the browser to choose files. */
  choose: () => void
} | null>(null)

export function useUploads() {
  const uploads = useContext(UploadsContext)
  if (!uploads) throw new Error('useUploads must be used inside <UploadsProvider>')
  return uploads
}

/** Same limit as MAX_UPLOAD_BYTES on the server, which has the final say. */
const MAX_MEGABYTES = 20

export const ALLOWED_FILES = `PDF or plain text, up to ${MAX_MEGABYTES} MB each`

export function problemOf({ name, size }: File): string | null {
  if (!/\.(pdf|txt)$/i.test(name)) return 'Only PDF and plain text files (.txt) are possible.'
  if (size > MAX_MEGABYTES * 1024 * 1024) return `Files can be at most ${MAX_MEGABYTES} MB.`
  return null
}
