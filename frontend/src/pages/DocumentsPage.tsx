import { useState } from 'react'
import { useParams } from 'react-router'

import { Button, Card, ErrorNote } from '../components/ui'
import {
  type Document,
  PAGE_SIZE,
  useDocumentActions,
  useDocuments,
} from '../features/documents/queries'
import { useOrganizations } from '../features/organizations/queries'

const CONSENT_QUESTION = `Allow "{name}" to be sent to external AI providers?

Passages from it may be sent to Google (Gemini) or Groq with any member's question. If a member starts a workflow, such as a summary, all of its text may be sent.

- Google: on the free tier, it may use them to improve its products, and people may review them.
- Groq: it says that it normally does not keep them, but may store them for up to 30 days to investigate errors or misuse.

Only continue if the document contains nothing confidential or personal.`

const PROCESS_AGAIN_QUESTION = `Process "{name}" again?

The app divides its text into passages in a better way now. This can improve new answers.

- Until it is ready, it cannot be searched. This usually takes a few seconds.
- Older chats and workflow results stay, but they can no longer show the passages that they cite from this document. This cannot be undone.`

/** Same limit as MAX_UPLOAD_BYTES on the server, which has the final say. */
const MAX_MEGABYTES = 20

const STATUS: Record<Document['status'], { label: string; style: string }> = {
  uploaded: { label: 'Waiting', style: 'bg-slate-100 text-slate-700' },
  processing: { label: 'Processing…', style: 'bg-blue-100 text-blue-800' },
  ready: { label: 'Ready', style: 'bg-green-100 text-green-800' },
  failed: { label: 'Failed', style: 'bg-red-100 text-red-800' },
}

/** After an error, there is "Retry" instead, which does the same. */
const canProcessAgain = (document: Document) =>
  document.can_manage && document.is_outdated && !document.error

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
  const { upload, download, retry, setExternalAI, remove } = useDocumentActions(organizationId)
  const { data: organizations } = useOrganizations()
  const myRole = organizations?.find((item) => item.id === organizationId)?.my_role
  // Only hides the switch; the server refuses members as well.
  const canSetExternalAI = myRole === 'owner' || myRole === 'admin'
  const actionError =
    fileError ?? (upload.error ?? download.error ?? retry.error ?? setExternalAI.error ?? remove.error)?.message ?? null

  if (isPending) return <p className="text-sm text-slate-500">Loading…</p>
  if (error) return <ErrorNote>{error.message}</ErrorNote>

  function resetMessages() {
    setFileError(null)
    upload.reset()
    download.reset()
    retry.reset()
    setExternalAI.reset()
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

  function changeExternalAI(document: Document, allowed: boolean) {
    // A function, so that a "$" in the filename is not treated as a replacement pattern.
    const question = CONSENT_QUESTION.replace('{name}', () => document.filename)
    if (allowed && !window.confirm(question)) return
    resetMessages()
    setExternalAI.mutate({ documentId: document.id, allowed })
  }

  function processAgain(document: Document) {
    const question = PROCESS_AGAIN_QUESTION.replace('{name}', () => document.filename)
    if (!window.confirm(question)) return
    resetMessages()
    retry.mutate(document.id)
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
                {canSetExternalAI ? (
                  <label className="mt-1 flex w-fit items-center gap-2 text-slate-600">
                    <input
                      type="checkbox"
                      aria-label={`Allow external AI for ${document.filename}`}
                      checked={document.external_ai_allowed}
                      disabled={setExternalAI.isPending}
                      onChange={(event) => changeExternalAI(document, event.target.checked)}
                    />
                    Allow external AI
                  </label>
                ) : (
                  <p className="mt-1 text-slate-600">
                    External AI: {document.external_ai_allowed ? 'allowed' : 'not allowed'}
                  </p>
                )}
                {document.error && <p className="text-red-700">{document.error}</p>}
                {canProcessAgain(document) && (
                  <p className="text-slate-600">
                    Processed by an older version of the app. Processing it again can improve answers.
                  </p>
                )}
              </div>
              <span
                className={`rounded-full px-2 py-0.5 text-xs ${STATUS[document.status].style}`}
              >
                {STATUS[document.status].label}
              </span>
              {document.can_manage && document.error && (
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
              {canProcessAgain(document) && (
                <button
                  type="button"
                  aria-label={`Process ${document.filename} again`}
                  className="text-blue-700 hover:underline disabled:opacity-50"
                  disabled={retry.isPending}
                  onClick={() => processAgain(document)}
                >
                  Process again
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
