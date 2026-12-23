import type { Schema } from '../api/client'

export type Citation = Schema<'CitationResponse'>

const elementId = (owner: string, number: number) => `source-${owner}-${number}`

function open(owner: string, number: number) {
  const source = document.getElementById(elementId(owner, number))
  if (source instanceof HTMLDetailsElement) {
    source.open = true
    source.scrollIntoView({ block: 'nearest' })
  }
}

/**
 * Text with sources such as [3], which open the passage in the `SourceList` of the same `owner`.
 * Always plain text: nothing that a model wrote is ever interpreted as HTML.
 */
export function CitedText({
  text,
  owner,
  citations,
}: {
  text: string
  owner: string
  citations: Citation[]
}) {
  const numbers = new Set(citations.map((citation) => citation.number))
  return (
    <p className="break-words whitespace-pre-wrap">
      {text.split(/(\[\d+\])/).map((part, index) => {
        const number = Number(/^\[(\d+)\]$/.exec(part)?.[1])
        return numbers.has(number) ? (
          <button
            key={index}
            type="button"
            aria-label={`Show source ${number}`}
            className="text-blue-700 hover:underline"
            onClick={() => open(owner, number)}
          >
            {part}
          </button>
        ) : (
          part
        )
      })}
    </p>
  )
}

/** The passages that a text cites, closed until somebody wants to read them. */
export function SourceList({ owner, citations }: { owner: string; citations: Citation[] }) {
  return citations.map((citation) => (
    <details
      key={citation.number}
      id={elementId(owner, citation.number)}
      className="scroll-my-4 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2"
    >
      <summary className="cursor-pointer break-words text-slate-700">
        [{citation.number}] {citation.filename ?? 'Deleted document'}
        {citation.page_number !== null && `, page ${citation.page_number}`}
      </summary>
      <p className="mt-2 break-words whitespace-pre-wrap text-slate-600">
        {citation.snippet ?? 'This passage is no longer available.'}
      </p>
    </details>
  ))
}
