import { type ReactNode, useId, useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { buttonLook } from '../../components/buttonLook'
import { Confirm } from '../../components/Confirm'
import { fullDay } from '../../components/dates'
import { Problem } from '../../components/fields'
import { Icon } from '../../components/Icon'
import { DocumentNote } from './DocumentStatus'
import { formatSize } from './formatSize'
import {
  type Document,
  useDeleteDocument,
  useDocument,
  useDocumentActions,
  useDocumentStatus,
} from './queries'
import { hasNote, STATUS } from './status'

/** Everything about one document. On a wide screen next to the list, and otherwise instead of it. */
export function DocumentDetails({
  organizationId,
  documentId,
  known,
  listAddress,
  hasClose,
  isManager,
}: {
  organizationId: string
  documentId: string
  /** What the list already knows about it, so that nobody has to wait. */
  known: Document | undefined
  listAddress: string
  hasClose: boolean
  isManager: boolean
}) {
  const { data: document, error } = useDocument(organizationId, documentId, known)
  const { data: status } = useDocumentStatus(organizationId, documentId)

  if (error) return <Problem>{error.message}</Problem>
  if (!document) return <p className="appears-late text-quiet">Loading…</p>

  const isReady = document.status === 'ready' && status?.status === 'ready'
  const seconds = isReady ? secondsBetween(status.started_at, status.completed_at) : null
  return (
    <>
      <div className="flex items-start gap-3">
        <h2 className="min-w-0 grow font-display text-[1.44rem] leading-tight font-bold wrap-anywhere xl:text-xl">
          {document.filename}
        </h2>
        {hasClose && (
          <Link
            to={listAddress}
            preventScrollReset
            aria-label="Close"
            className="-m-2 grid size-10 shrink-0 place-items-center rounded-xl hover:bg-brand/10 focus-visible:outline-2 focus-visible:outline-brand"
          >
            <Icon name="close" />
          </Link>
        )}
      </div>
      <p className="mt-1 mb-5 text-sm text-quiet">
        {document.mime_type === 'application/pdf' ? 'PDF' : 'Plain text'},{' '}
        {formatSize(document.size_bytes)}
      </p>
      <dl className="space-y-2.75 text-[0.9rem]">
        <Fact name="Status">{STATUS[document.status].label}</Fact>
        {isReady && <Fact name="Passages">{status.chunk_count.toLocaleString('en-GB')}</Fact>}
        {seconds && <Fact name="Processing time">{seconds}</Fact>}
        <Fact name="Added">{fullDay(document.created_at)}</Fact>
        <Fact name="Added by">
          {document.uploaded_by_name ?? document.uploaded_by_email ?? 'Somebody who left'}
        </Fact>
      </dl>
      {hasNote(document) && (
        <div className="mt-4">
          <DocumentNote organizationId={organizationId} document={document} />
        </div>
      )}
      <div className="mt-6 mb-6.5 border-t border-brand/20 pt-6">
        <ExternalAI organizationId={organizationId} document={document} isManager={isManager} />
      </div>
      <FileActions
        organizationId={organizationId}
        document={document}
        listAddress={listAddress}
      />
    </>
  )
}

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="text-quiet">{name}</dt>
      <dd className="min-w-0 text-right font-semibold wrap-anywhere">{children}</dd>
    </div>
  )
}

function secondsBetween(from: string | null, to: string | null): string | null {
  if (!from || !to) return null
  const seconds = (new Date(to).getTime() - new Date(from).getTime()) / 1000
  if (seconds < 60) return `${seconds.toFixed(1)} seconds`
  return `${Math.floor(seconds / 60)} min ${Math.round(seconds % 60)} s`
}

/** The consent for this document. The server refuses a change by ordinary members as well. */
function ExternalAI({
  organizationId,
  document,
  isManager,
}: {
  organizationId: string
  document: Document
  isManager: boolean
}) {
  const { setExternalAI } = useDocumentActions(organizationId)
  const [isAsking, setIsAsking] = useState(false)
  const id = useId()
  const isAllowed = document.external_ai_allowed
  const change = (allowed: boolean) =>
    setExternalAI.mutate(
      { documentId: document.id, allowed },
      { onSuccess: () => setIsAsking(false) },
    )
  return (
    <>
      <div className="flex min-h-6.5 items-center justify-between gap-3">
        <h3 id={`${id}-name`} className="text-[0.94rem] font-semibold">
          Allow external AI
        </h3>
        {isManager ? (
          <button
            type="button"
            role="switch"
            aria-checked={isAllowed}
            aria-labelledby={`${id}-name`}
            aria-describedby={`${id}-meaning`}
            disabled={setExternalAI.isPending}
            onClick={() => {
              setExternalAI.reset()
              if (isAllowed) change(false)
              else setIsAsking(true)
            }}
            className="group h-6.5 w-11 shrink-0 cursor-pointer rounded-full bg-quiet/70 p-0.75 transition-colors aria-checked:bg-brand focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
          >
            <span className="block size-5 rounded-full bg-white transition-transform group-aria-checked:translate-x-4.5" />
          </button>
        ) : (
          <span className="text-[0.9rem] font-semibold">{isAllowed ? 'Allowed' : 'Off'}</span>
        )}
      </div>
      <p id={`${id}-meaning`} className="mt-2.5 text-[0.88rem] leading-normal text-pretty text-ink/80">
        {isAllowed
          ? 'Passages from this document can be sent to Google or Groq. A workflow can send its whole text.'
          : 'Off means that this document is never sent to Google or Groq.'}{' '}
        Only owners and admins can change this.
      </p>
      {setExternalAI.error && !isAsking && (
        <div className="mt-3">
          <Problem>{setExternalAI.error.message}</Problem>
        </div>
      )}
      {isAsking && (
        <Confirm
          title={`Allow external AI for ${document.filename}?`}
          action="Allow external AI"
          isBusy={setExternalAI.isPending}
          error={setExternalAI.error}
          onConfirm={() => change(true)}
          onClose={() => setIsAsking(false)}
        >
          <p>
            Passages from it may be sent to Google or Groq with any member&rsquo;s question. A
            workflow may send its whole text.
          </p>
          <p>
            On the free tier, Google may use it to improve its products, and people may review it.
            Groq says that it normally does not keep it, but it may store it for up to 30 days to
            investigate errors or misuse.
          </p>
          <p>
            <strong>Only continue if it contains nothing confidential or personal.</strong>
          </p>
        </Confirm>
      )}
    </>
  )
}

function FileActions({
  organizationId,
  document,
  listAddress,
}: {
  organizationId: string
  document: Document
  listAddress: string
}) {
  const navigate = useNavigate()
  const { download } = useDocumentActions(organizationId)
  const remove = useDeleteDocument(organizationId, () => {
    void navigate(listAddress, { replace: true, preventScrollReset: true })
  })
  const [isAsking, setIsAsking] = useState(false)
  return (
    <div className="xl:mt-auto">
      {download.error && (
        <div className="mb-3">
          <Problem>{download.error.message}</Problem>
        </div>
      )}
      <div className="grid auto-cols-fr grid-flow-col gap-2.5">
        <button
          type="button"
          disabled={download.isPending}
          onClick={() => download.mutate(document.id)}
          className={buttonLook('light')}
        >
          <Icon name="download" />
          Download
        </button>
        {document.can_manage && (
          <button
            type="button"
            onClick={() => {
              remove.reset()
              setIsAsking(true)
            }}
            className={buttonLook('danger')}
          >
            <Icon name="trash" />
            Delete
          </button>
        )}
      </div>
      {isAsking && (
        <Confirm
          title={`Delete ${document.filename}?`}
          action="Delete"
          isDangerous
          isBusy={remove.isPending}
          error={remove.error}
          onConfirm={() => remove.mutate(document.id)}
          onClose={() => setIsAsking(false)}
        >
          <p>
            Nobody in this organization can search it or download it any more. Older answers stay, but
            they can no longer show passages from it.
          </p>
          <p>
            <strong>This cannot be undone.</strong>
          </p>
        </Confirm>
      )}
    </div>
  )
}
