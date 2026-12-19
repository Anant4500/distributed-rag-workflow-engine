import { useState } from 'react'
import { useParams } from 'react-router'

import { Button, Card, ErrorNote } from '../components/ui'
import {
  type Document,
  PAGE_SIZE,
  useDocumentActions,
  useDocuments,
} from '../features/documents/queries'

/** Same limit as MAX_UPLOAD_BYTES on the server, which has the final say. */
const MAX_MEGABYTES = 20

const STATUS: Record<Document['status'], { label: string; style: string }> = {
  uploaded: { label: 'Waiting', style: 'bg-slate-100 text-slate-700' },
  processing: { label: 'Processing…', style: 'bg-blue-100 text-blue-800' },
  ready: { label: 'Ready', style: 'bg-green-100 text-green-800' },
  failed: { label: 'Failed', style: 'bg-red-100 text-red-800' },
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

export function DocumentsPage() {
  const { organizationId = '' } = useParams()
  // `key` resets the page number and messages when switching organization.
  return <Documents key={organizationId} organizationId={organizationId} />
}

function Documents({ organizationId }: { organizationId: string }) {
  const [page, setPage] = useState(0)
  const [fileError, setFileError] = useState<string | null>(null)
  const { data, error, isPending } = useDocuments(organizationId, page)
  const { upload, download, retry, remove } = useDocumentActions(organizationId)
  const actionError =
    fileError ?? (upload.error ?? download.error ?? retry.error ?? remove.error)?.message ?? null

  if (isPending) return <p className="text-sm text-slate-500">Loading…</p>
  if (error) return <ErrorNote>{error.message}</ErrorNote>

  function resetMessages() {
    setFileError(null)
    upload.reset()
    download.reset()
    retry.reset()
    remove.reset()
  }

  function uploadFile(form: HTMLFormElement) {
    resetMessages()
    const file = new FormData(form).get('file')
    if (!(file instanceof File) || !file.name) return
    if (file.size > MAX_MEGABYTES * 1024 * 1024) {
      setFileError(`Files can be at most ${MAX_MEGABYTES} MB.`)
      return
    }
    upload.mutate(file, {
      onSuccess: () => {
        form.reset()
        setPage(0) // the new document is at the top of the first page
      },
    })
  }

  function removeDocument(document: Document) {
    if (!window.confirm(`Permanently delete "${document.filename}"?`)) return
    resetMessages()
    const wasLastOnPage = data?.items.length === 1 && page > 0
    remove.mutate(document.id, {
      onSuccess: () => {
        if (wasLastOnPage) setPage(page - 1)
      },
    })
  }

  const hasMore = (page + 1) * PAGE_SIZE < data.total

  return (
    <div className="space-y-6">
      <Card>
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(event) => {
            event.preventDefault()
            uploadFile(event.currentTarget)
          }}
        >
          <label className="min-w-56 grow space-y-1">
            <span className="block text-sm font-medium text-slate-700">Upload a document</span>
            <input
              name="file"
              type="file"
              accept=".pdf,.txt"
              required
              className="block w-full text-sm file:mr-3 file:rounded-lg file:border-0 file:bg-slate-100 file:px-3 file:py-2"
            />
            <span className="block text-xs text-slate-500">
              PDF or plain text, up to {MAX_MEGABYTES} MB. Visible to everyone in this organization.
            </span>
          </label>
          <Button type="submit" disabled={upload.isPending}>
            {upload.isPending ? 'Uploading…' : 'Upload'}
          </Button>
        </form>
      </Card>
      {actionError && <ErrorNote>{actionError}</ErrorNote>}
      <Card>
        <h2 className="mb-2 text-lg font-semibold">Documents ({data.total})</h2>
        {data.total === 0 && <p className="text-sm text-slate-500">No documents yet.</p>}
        <ul className="divide-y divide-slate-100">
          {data.items.map((document) => (
            <li key={document.id} className="flex flex-wrap items-center gap-3 py-3 text-sm">
              <div className="min-w-0 grow basis-64">
                <p className="font-medium break-words">{document.filename}</p>
                <p className="text-slate-500">
                  {formatSize(document.size_bytes)} ·{' '}
                  {new Date(document.created_at).toLocaleString()} ·{' '}
                  {document.uploaded_by_email ?? 'former user'}
                </p>
                {document.error && <p className="text-red-700">{document.error}</p>}
              </div>
              <span
                className={`rounded-full px-2 py-0.5 text-xs ${STATUS[document.status].style}`}
              >
                {STATUS[document.status].label}
              </span>
              {document.can_manage && document.status === 'failed' && (
                <button
                  type="button"
                  aria-label={`Retry ${document.filename}`}
                  className="text-blue-700 hover:underline disabled:opacity-50"
                  disabled={retry.isPending}
                  onClick={() => {
                    resetMessages()
                    retry.mutate(document.id)
                  }}
                >
                  Retry
                </button>
              )}
              <button
                type="button"
                aria-label={`Download ${document.filename}`}
                className="text-blue-700 hover:underline disabled:opacity-50"
                disabled={download.isPending}
                onClick={() => {
                  resetMessages()
                  download.mutate(document.id)
                }}
              >
                Download
              </button>
              {document.can_manage && (
                <button
                  type="button"
                  aria-label={`Delete ${document.filename}`}
                  className="text-red-700 hover:underline disabled:opacity-50"
                  disabled={remove.isPending}
                  onClick={() => removeDocument(document)}
                >
                  Delete
                </button>
              )}
            </li>
          ))}
        </ul>
        {(page > 0 || hasMore) && (
          <div className="mt-4 flex gap-3">
            <Button disabled={page === 0} onClick={() => setPage(page - 1)}>
              Newer
            </Button>
            <Button disabled={!hasMore} onClick={() => setPage(page + 1)}>
              Older
            </Button>
          </div>
        )}
      </Card>
    </div>
  )
}
