import { ErrorNote } from '../../components/ui'
import { type Document, useAllDocuments } from '../documents/queries'

/** Why a document cannot be chosen, or null. The server checks the same again. */
function problemOf(document: Document, isExternal: boolean): string | null {
  if (document.status === 'failed') return 'could not be processed'
  if (document.status !== 'ready') return 'still being processed'
  if (isExternal && !document.external_ai_allowed) return 'external AI is not allowed'
  return null
}

/** The newest documents. Those that cannot be used are shown too, with the reason. */
export function DocumentPicker({
  organizationId,
  isExternal,
  chosen,
  onChange,
}: {
  organizationId: string
  isExternal: boolean
  chosen: string[]
  onChange: (documentIds: string[]) => void
}) {
  const { data, error } = useAllDocuments(organizationId)
  if (error) return <ErrorNote>{error.message}</ErrorNote>
  if (!data) return <p className="text-sm text-slate-500">Loading…</p>
  if (data.total === 0) {
    return <p className="text-sm text-slate-500">No documents yet. Upload one on the Documents page.</p>
  }

  return (
    <fieldset className="space-y-1">
      <legend className="text-sm font-medium text-slate-700">Document</legend>
      <ul className="max-h-72 divide-y divide-slate-100 overflow-y-auto rounded-lg border border-slate-300">
        {data.items.map((document) => {
          const problem = problemOf(document, isExternal)
          return (
            <li key={document.id}>
              <label
                className={`flex items-start gap-3 px-3 py-2 text-sm ${problem ? 'text-slate-500' : 'cursor-pointer hover:bg-slate-50'}`}
              >
                <input
                  type="radio"
                  name="document"
                  className="mt-0.5"
                  checked={chosen.includes(document.id)}
                  disabled={problem !== null}
                  onChange={() => onChange([document.id])}
                />
                <span className="min-w-0 break-words">
                  {document.filename}
                  {problem && <span className="block text-xs">Not available: {problem}</span>}
                </span>
              </label>
            </li>
          )
        })}
      </ul>
      {data.total > data.items.length && (
        <p className="text-xs text-slate-500">
          These are the newest {data.items.length} of {data.total} documents.
        </p>
      )}
    </fieldset>
  )
}
