import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { buttonLook } from '../components/buttonLook'
import { Columns, SidePanel } from '../components/Columns'
import { dayOf } from '../components/dates'
import { Problem } from '../components/fields'
import { Icon } from '../components/Icon'
import { useIsWide } from '../components/useIsWide'
import { useLater } from '../components/useLater'
import { DocumentDetails } from '../features/documents/DocumentDetails'
import { DocumentNote, DocumentStatus } from '../features/documents/DocumentStatus'
import { DropZone } from '../features/documents/DropZone'
import { formatSize } from '../features/documents/formatSize'
import { type Document, PAGE_SIZE, useDocuments } from '../features/documents/queries'
import { hasNote } from '../features/documents/status'
import { UploadList } from '../features/documents/UploadList'
import { ALLOWED_FILES, useUploads } from '../features/documents/uploads'
import { WhoAddsDocuments } from '../features/documents/WhoAddsDocuments'
import { ActionButton } from '../features/frame/actions'
import { Page } from '../features/frame/Page'
import { PART } from '../features/organizations/headings'
import { type Organization, useOrganizations } from '../features/organizations/queries'
import { isAtLeast } from '../features/organizations/roles'

export function DocumentsPage() {
  const { organizationId, documentId } = useParams()
  const { data: organizations } = useOrganizations()
  const organization = organizations?.find(({ id }) => id === organizationId)
  if (!organization) return null // `RequireOrganization` has checked it
  // `key` resets the search when switching the organization.
  return <Documents key={organizationId} organization={organization} documentId={documentId} />
}

/**
 * All documents. A wide screen shows the chosen one next to the list, or the area for new files. A
 * smaller screen shows the chosen one instead of the list.
 */
function Documents({
  organization: { id: organizationId, name, my_role },
  documentId,
}: {
  organization: Organization
  documentId: string | undefined
}) {
  const isWide = useIsWide()
  const { choose } = useUploads()
  const mayAdd = isAtLeast(my_role, 'editor')
  const [page, setPage] = useState(0)
  const [search, setSearch] = useState('')
  const searched = useLater(search.trim())
  const { data, error, isPending } = useDocuments(organizationId, page, searched)
  const listAddress = `/organizations/${organizationId}/documents`

  const details = documentId && (
    <DocumentDetails
      key={documentId}
      organizationId={organizationId}
      documentId={documentId}
      known={data?.items.find(({ id }) => id === documentId)}
      listAddress={listAddress}
      hasClose={isWide}
      isManager={isAtLeast(my_role, 'admin')}
    />
  )
  if (details && !isWide) {
    return (
      <Page title="Documents" backTo={listAddress}>
        <div className="max-w-160">{details}</div>
      </Page>
    )
  }

  // Deleting the last document of a page leaves it empty.
  const lastPage = data ? Math.max(0, Math.ceil(data.total / PAGE_SIZE) - 1) : page
  if (page > lastPage) setPage(lastPage)

  const isEmpty = data?.total === 0 && !searched
  const dropZone = mayAdd ? (
    <DropZone className="min-h-52 grow rounded-2xl">
      <strong className="mt-2 font-display text-xl">
        <span className="pointer-coarse:hidden">Drop files here</span>
        <span className="pointer-fine:hidden">Add documents</span>
      </strong>
      <span className="mt-1.5 text-sm text-quiet">{ALLOWED_FILES}.</span>
      <span className="text-sm text-balance wrap-anywhere text-quiet">
        Everyone in {name} can see them.
      </span>
      <span className={`mt-4 ${buttonLook('main')}`}>Choose files</span>
    </DropZone>
  ) : (
    <section>
      <h2 className={`mb-3 ${PART}`}>Who adds documents?</h2>
      <WhoAddsDocuments organizationId={organizationId} />
    </section>
  )
  return (
    <Page
      title="Documents"
      actions={
        mayAdd &&
        (documentId || !isWide) && (
          <ActionButton icon="upload" label="Upload documents" isMain onClick={choose} />
        )
      }
    >
      <Columns
        side={
          isWide && (
            <SidePanel label={documentId ? 'Document' : mayAdd ? 'New documents' : 'Who adds documents'} stays>
              {details || dropZone}
            </SidePanel>
          )
        }
      >
        <label className="mb-3 flex h-11.5 items-center gap-2.5 rounded-[0.875rem] bg-brand-tint px-4 focus-within:outline-2 focus-within:outline-brand">
          <Icon name="search" className="size-5 shrink-0 text-quiet" />
          <span className="sr-only">Search by file name</span>
          <input
            type="search"
            placeholder="Search by file name"
            value={search}
            maxLength={255}
            onChange={(event) => {
              setSearch(event.target.value)
              setPage(0)
            }}
            className="h-full min-w-0 grow bg-transparent outline-none placeholder:text-quiet"
          />
        </label>
        <UploadList />
        {error && <Problem>{error.message}</Problem>}
        {isPending && <p className="appears-late text-quiet">Loading…</p>}
        {isEmpty && (
          <div className="py-3 text-quiet">
            <p className="mb-4">There are no documents yet.</p>
            {!isWide && dropZone}
          </div>
        )}
        {data?.total === 0 && searched && (
          <p role="status" className="py-3 wrap-anywhere text-quiet">
            No file name contains “{searched}”.
          </p>
        )}
        {data && data.total > 0 && (
          <>
            <div
              aria-hidden="true"
              className={`${GRID} hidden min-h-8 text-[0.81rem] text-quiet md:grid`}
            >
              <span className="col-start-2">Name</span>
              <span>Size</span>
              <span>Added</span>
              <span>External AI</span>
              <span>Status</span>
            </div>
            <ul aria-label="Documents">
              {data.items.map((document) => (
                <Row
                  key={document.id}
                  organizationId={organizationId}
                  document={document}
                  address={`${listAddress}/${document.id}`}
                  isChosen={document.id === documentId}
                  isWide={isWide}
                />
              ))}
            </ul>
            {lastPage > 0 && (
              <nav aria-label="Pages" className="mt-5 flex items-center gap-3 text-sm text-quiet">
                <button
                  type="button"
                  disabled={page === 0}
                  onClick={() => setPage(page - 1)}
                  className={buttonLook('light')}
                >
                  Newer
                </button>
                <button
                  type="button"
                  disabled={page === lastPage}
                  onClick={() => setPage(page + 1)}
                  className={buttonLook('light')}
                >
                  Older
                </button>
                <span>
                  {page * PAGE_SIZE + 1} to {Math.min((page + 1) * PAGE_SIZE, data.total)} of{' '}
                  {data.total}
                </span>
              </nav>
            )}
          </>
        )}
      </Columns>
    </Page>
  )
}

const GRID =
  '-mx-3 grid grid-cols-[1.25rem_minmax(0,1fr)_auto] items-center gap-x-3 px-3 md:grid-cols-[1.25rem_minmax(0,1fr)_3.9rem_4.4rem_5.4rem_6.5rem]'

function Row({
  organizationId,
  document,
  address,
  isChosen,
  isWide,
}: {
  organizationId: string
  document: Document
  address: string
  isChosen: boolean
  isWide: boolean
}) {
  const size = formatSize(document.size_bytes)
  const day = dayOf(document.created_at)
  return (
    <li
      className={`${GRID} relative rounded-xl after:absolute after:inset-x-3 after:bottom-0 after:h-px after:bg-ink/8 ${isChosen ? 'bg-brand-tint after:hidden' : 'hover:bg-brand-tint/60'}`}
    >
      <Icon name="documents" className="size-5 text-brand" />
      <div className="min-w-0 py-3 text-[0.9rem]">
        {/* The link is as large as the row. */}
        <Link
          to={address}
          title={document.filename}
          aria-current={isChosen ? 'true' : undefined}
          preventScrollReset={isWide}
          className={`block truncate leading-normal before:absolute before:inset-0 before:rounded-xl focus-visible:outline-none focus-visible:before:outline-2 focus-visible:before:-outline-offset-2 focus-visible:before:outline-brand ${isChosen ? 'font-bold text-brand' : 'font-medium'}`}
        >
          {document.filename}
        </Link>
        <p className="text-[0.81rem] text-quiet md:hidden">
          {size}, {day === 'Today' || day === 'Yesterday' ? day.toLowerCase() : day}
        </p>
      </div>
      <span className="hidden text-[0.84rem] whitespace-nowrap text-quiet md:block">{size}</span>
      <span className="hidden text-[0.84rem] whitespace-nowrap text-quiet md:block">{day}</span>
      <span
        className={`hidden text-[0.84rem] md:block ${document.external_ai_allowed ? 'font-semibold text-brand' : 'text-quiet'}`}
      >
        <span className="sr-only">External AI: </span>
        {document.external_ai_allowed ? 'Allowed' : 'Off'}
      </span>
      <DocumentStatus document={document} />
      {hasNote(document) && (
        <div className="relative col-start-2 col-end-7 -mt-1.5 hidden w-fit pb-3.5 md:block">
          <DocumentNote organizationId={organizationId} document={document} />
        </div>
      )}
    </li>
  )
}
