import { Link } from 'react-router'

import type { AIInfo } from './queries'

/** How many documents are searched, and why some are not. */
export function SearchedDocuments({
  info: { searchable_documents: count, excluded_documents: excluded },
  organizationId,
}: {
  info: AIInfo
  organizationId: string
}) {
  const isOne = excluded === 1
  return (
    <>
      {count > 0 ? (
        `Searches ${count} ${count === 1 ? 'document' : 'documents'}. `
      ) : (
        <>
          There is no document to search yet.{' '}
          <Link to={`/organizations/${organizationId}/documents`} className="text-brand underline">
            Go to the documents
          </Link>
          {'. '}
        </>
      )}
      {excluded > 0 &&
        `${excluded} ${isOne ? 'is' : 'are'} not searched, because external AI is not allowed for ${isOne ? 'it or it needs' : 'them or they need'} to be processed again. `}
    </>
  )
}
