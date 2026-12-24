import { type ReactNode, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'

import { useDocumentActions } from './queries'
import { problemOf, type Upload, UploadsContext } from './uploads'

const hasFiles = (event: DragEvent) => event.dataTransfer?.types.includes('Files')

/** Uploads files one after the other. It goes on while somebody looks at other pages. */
export function UploadsProvider({
  organizationId,
  children,
}: {
  organizationId: string
  children: ReactNode
}) {
  const navigate = useNavigate()
  const { upload } = useDocumentActions(organizationId)
  const [uploads, setUploads] = useState<Upload[]>([])
  const input = useRef<HTMLInputElement>(null)
  const nextId = useRef(0)
  const queue = useRef<Promise<void>>(Promise.resolve())

  // A file that misses the area for it would otherwise replace the app in this browser tab.
  useEffect(() => {
    const ignore = (event: DragEvent) => {
      if (hasFiles(event)) event.preventDefault()
    }
    window.addEventListener('dragover', ignore)
    window.addEventListener('drop', ignore)
    return () => {
      window.removeEventListener('dragover', ignore)
      window.removeEventListener('drop', ignore)
    }
  }, [])

  const dismiss = (id: number) => setUploads((all) => all.filter((item) => item.id !== id))

  async function send({ id, file }: Upload) {
    try {
      await upload.mutateAsync(file)
      dismiss(id) // the list of documents shows it now
    } catch (error) {
      const problem = error instanceof Error ? error.message : 'Could not upload this file.'
      setUploads((all) => all.map((item) => (item.id === id ? { ...item, problem } : item)))
    }
  }

  function add(files: File[]) {
    if (!files.length) return
    const added = files.map((file) => ({ id: nextId.current++, file, problem: problemOf(file) }))
    setUploads((all) => [...all, ...added])
    for (const item of added) {
      if (!item.problem) queue.current = queue.current.then(() => send(item))
    }
    void navigate(`/organizations/${organizationId}/documents`) // where people see what happens
  }

  return (
    <UploadsContext value={{ uploads, add, dismiss, choose: () => input.current?.click() }}>
      {children}
      <input
        ref={input}
        type="file"
        multiple
        accept=".pdf,.txt"
        aria-label="Choose files to upload"
        className="hidden"
        onChange={(event) => {
          add(Array.from(event.target.files ?? []))
          event.target.value = '' // so that the same file can be chosen again
        }}
      />
    </UploadsContext>
  )
}
