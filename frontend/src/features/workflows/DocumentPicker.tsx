import { Link } from 'react-router'

import { Choice } from '../../components/Choice'
import { Problem } from '../../components/fields'
import { Loading } from '../../components/Loading'
import { type Document, useAllDocuments } from '../documents/queries'

/** Why a document cannot be chosen, or null. The server checks the same again. */
function problemOf(document: Document, isExternal: boolean): string | null {
  if (document.status === 'failed') return 'could not be processed'
  if (document.status !== 'ready') return 'still being processed'
  if (isExternal && !document.external_ai_allowed) return 'external AI is not allowed'
  return null
}

/**
 * Choose up to `max` of the newest documents, in the order of the clicks. Those that cannot be used
 * are shown too, with the reason.
 */
export function DocumentPicker({
  organizationId,
  isExternal,
  max,
  chosen,
  onChange,
}: {
  organizationId: string
  isExternal: boolean
  max: number
  chosen: string[]
  onChange: (documentIds: string[]) => void
}) {
  const { data, error } = useAllDocuments(organizationId)
  if (error) return <Problem>{error.message}</Problem>
  if (!data) return <Loading />
  if (data.total === 0) {
    return (
      <p className="text-quiet">
        There are no documents yet.{' '}
        <Link
          to={`/organizations/${organizationId}/documents`}
          className="font-semibold text-brand hover:underline"
        >
          Go to the documents
        </Link>
      </p>
    )
  }

  return (
    <fieldset>
      <legend className="mb-1 text-[0.97rem] font-bold">
        {max === 1 ? 'Document' : 'Documents'}{' '}
        <span className="ml-1.5 text-[0.84rem] font-normal text-quiet">
          {max === 1 ? 'Choose one' : `Choose 2 or ${max}`}
        </span>
      </legend>
      {/* It scrolls, so that the button to start stays close. */}
      <ul className="relative -mx-2 grid max-h-90 gap-x-8.5 overflow-y-auto quiet-scrollbar px-2 md:max-h-108 md:grid-cols-2">
        {data.items.map((document) => {
          const problem = problemOf(document, isExternal)
          const position = chosen.indexOf(document.id) + 1 // 0 if it is not chosen
          const isFull = max > 1 && !position && chosen.length >= max
          return (
            <li key={document.id} className="min-w-0 border-b border-ink/8">
              <label
                title={document.filename}
                className={`flex min-h-11 items-center gap-2.75 py-1 text-[0.9rem] md:min-h-10.5 ${problem ? 'text-quiet' : 'cursor-pointer'}`}
              >
                <Choice
                  type={max === 1 ? 'radio' : 'checkbox'}
                  name="document"
                  checked={position > 0}
                  disabled={problem !== null || isFull}
                  onChange={() => {
                    if (max === 1) onChange([document.id])
                    else if (position) onChange(chosen.filter((id) => id !== document.id))
                    else onChange([...chosen, document.id])
                  }}
                />
                <span className="min-w-0 grow leading-snug">
                  <span className={`block truncate ${position ? 'font-semibold' : ''}`}>
                    {document.filename}
                  </span>
                  {problem && <span className="block text-[0.78rem]">Not possible: {problem}</span>}
                </span>
                {max > 1 && position > 0 && (
                  <span className="shrink-0 rounded-[0.44rem] bg-brand-tint px-2 py-0.5 text-[0.78rem] font-semibold text-brand">
                    Document {position}
                  </span>
                )}
              </label>
            </li>
          )
        })}
      </ul>
      {data.total > data.items.length && (
        <p className="mt-2 text-[0.81rem] text-quiet">
          These are the newest {data.items.length} of {data.total} documents.
        </p>
      )}
    </fieldset>
  )
}
