import { type ReactNode, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'

import { buttonLook } from '../components/buttonLook'
import { Columns, SidePanel } from '../components/Columns'
import { dayOf } from '../components/dates'
import { Problem } from '../components/fields'
import { Icon } from '../components/Icon'
import { initial } from '../components/initial'
import { useIsWide } from '../components/useIsWide'
import { type Conversation, useAIInfo, useConversations } from '../features/chat/queries'
import { FreeAIWarning, QuestionForm } from '../features/chat/QuestionForm'
import { DropZone } from '../features/documents/DropZone'
import { type Document, useDocuments } from '../features/documents/queries'
import { ALLOWED_FILES, useUploads } from '../features/documents/uploads'
import { WhoAddsDocuments } from '../features/documents/WhoAddsDocuments'
import { ActionButton, ActionLink } from '../features/frame/actions'
import { Page } from '../features/frame/Page'
import { CodeBox } from '../features/organizations/CodeBox'
import { useJoining, useWaiting } from '../features/organizations/joining'
import { type Organization, useOrganizations } from '../features/organizations/queries'
import { isAtLeast } from '../features/organizations/roles'
import { runTitle } from '../features/workflows/labels'
import { isUnfinished, type Run, useRuns } from '../features/workflows/queries'

const HEADING =
  'mb-4 font-display text-[1.7rem] leading-tight font-bold tracking-[-0.015em] text-balance wrap-anywhere lg:mb-5 lg:text-[2.125rem]'
const SMALL_HEADING = 'font-display text-[1.19rem] leading-tight font-bold'
const LINK =
  'rounded-sm font-semibold text-brand hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'

export function OverviewPage() {
  const { organizationId } = useParams()
  const { data: organizations } = useOrganizations()
  const organization = organizations?.find(({ id }) => id === organizationId)
  if (!organization) return null // `RequireOrganization` has checked it
  // `key` empties the question box when switching the organization.
  return <Overview key={organizationId} organization={organization} />
}

/** Where people arrive in an organization. A new one shows how to begin. */
function Overview({ organization }: { organization: Organization }) {
  const { id } = organization
  const { choose } = useUploads()
  const documents = useDocuments(id)
  const chats = useConversations(id)
  const runs = useRuns(id)
  const isManager = isAtLeast(organization.my_role, 'admin')
  const error = documents.error ?? chats.error ?? runs.error

  if (!documents.data || !chats.data || !runs.data) {
    return (
      <Page title="Overview">
        {error ? (
          <Problem>{error.message}</Problem>
        ) : (
          <p className="appears-late text-quiet">Loading…</p>
        )}
      </Page>
    )
  }
  const isNew = !documents.data.total && !chats.data.length && !runs.data.length
  return (
    <Page
      title="Overview"
      actions={
        <>
          {isManager && !isNew && (
            <span className="contents max-lg:hidden">
              <ActionLink icon="invite" label="Invite people" to={`/organizations/${id}/members/invite`} />
            </span>
          )}
          {!isNew && isAtLeast(organization.my_role, 'editor') && (
            <ActionButton icon="upload" label="Upload documents" isMain onClick={choose} />
          )}
        </>
      }
    >
      {isNew ? (
        <FirstSteps organization={organization} />
      ) : (
        <Home
          organizationId={id}
          isManager={isManager}
          newest={documents.data.items.slice(0, 3)}
          chats={chats.data.slice(0, 5)}
          runs={runs.data.slice(0, 5)}
        />
      )}
    </Page>
  )
}

function Home({
  organizationId,
  isManager,
  newest,
  chats,
  runs,
}: {
  organizationId: string
  isManager: boolean
  newest: Document[]
  chats: Conversation[]
  runs: Run[]
}) {
  const isWide = useIsWide()
  const base = `/organizations/${organizationId}`
  const waiting = isManager && <Waiting organizationId={organizationId} />
  const files = <NewestDocuments organizationId={organizationId} newest={newest} />
  return (
    <Columns
      side={
        isWide && (
          <SidePanel label="News">
            {/* A line between the two, but not if nobody is waiting. */}
            <div className="[&>*+*]:mt-6.5 [&>*+*]:border-t [&>*+*]:border-brand/20 [&>*+*]:pt-6">
              {waiting}
              {files}
            </div>
          </SidePanel>
        )
      }
    >
      <div className="lg:pt-7">
        <h2 className={HEADING}>What do you want to know?</h2>
        <Ask organizationId={organizationId} />
        {!isWide && waiting && <div className="mt-5.5 empty:hidden">{waiting}</div>}
        <div className="mt-7 grid grid-cols-1 gap-x-9 gap-y-7 md:grid-cols-2 lg:mt-10">
          <Latest title="Your latest chats" all="All chats" address={`${base}/chat`}>
            {chats.map(({ id, title, created_at }) => (
              <Entry key={id} address={`${base}/chat/${id}`} title={title}>
                {dayOf(created_at)}
              </Entry>
            ))}
          </Latest>
          <Latest title="Your latest workflows" all="All workflows" address={`${base}/workflows`}>
            {runs.map((run) => (
              <Entry key={run.id} address={`${base}/workflows/${run.id}`} title={runTitle(run)}>
                {isUnfinished(run) ? (
                  <strong className="font-semibold text-brand">
                    {run.status === 'queued' ? 'Waiting' : 'Running'}
                  </strong>
                ) : run.status === 'failed' ? (
                  <strong className="font-semibold text-danger">Failed</strong>
                ) : (
                  dayOf(run.created_at)
                )}
              </Entry>
            ))}
          </Latest>
        </div>
        {!isWide && <div className="mt-7">{files}</div>}
      </div>
    </Columns>
  )
}

/** The chat page asks the question, so that the answer appears there. */
function Ask({ organizationId }: { organizationId: string }) {
  const navigate = useNavigate()
  const { data: info, error } = useAIInfo(organizationId)
  const [question, setQuestion] = useState('')
  if (error) return <Problem>{error.message}</Problem>
  if (!info) return <div className="h-34" />
  return (
    <QuestionForm
      info={info}
      question={question}
      onChange={setQuestion}
      onSubmit={() =>
        void navigate(`/organizations/${organizationId}/chat`, { state: { ask: question } })
      }
      isBusy={false}
      place="overview"
      hint={<FreeAIWarning info={info} />}
    />
  )
}

function Latest({
  title,
  all,
  address,
  children,
}: {
  title: string
  all: string
  address: string
  children: ReactNode[]
}) {
  return (
    <section>
      <div className="mb-1.5 flex items-baseline justify-between gap-3">
        <h3 className={SMALL_HEADING}>{title}</h3>
        <Link to={address} className={`shrink-0 text-sm ${LINK}`}>
          {all}
        </Link>
      </div>
      {children.length ? (
        <ul>{children}</ul>
      ) : (
        <p className="py-3 text-[0.9rem] text-quiet">There are none yet.</p>
      )}
    </section>
  )
}

function Entry({
  address,
  title,
  children,
}: {
  address: string
  title: string
  children: ReactNode
}) {
  return (
    <li className="border-b border-ink/8 last:border-0">
      <Link
        to={address}
        title={title}
        className="flex min-h-12 items-center gap-3 rounded-sm text-[0.9rem] hover:text-brand focus-visible:outline-2 focus-visible:outline-brand"
      >
        <span className="min-w-0 grow truncate">{title}</span>
        <span className="shrink-0 text-[0.81rem] text-quiet">{children}</span>
      </Link>
    </li>
  )
}

/** A colored box of its own on a small screen. A wide one has a panel around it. */
const SECTION = 'max-xl:rounded-[1.125rem] max-xl:bg-brand-tint max-xl:p-5'

const SHOWN_PEOPLE = 3

function Waiting({ organizationId }: { organizationId: string }) {
  const { data: people } = useWaiting(organizationId)
  if (!people?.length) return null
  const more = people.length - SHOWN_PEOPLE
  return (
    <section data-panel className={SECTION}>
      <h3 className={`mb-3 ${SMALL_HEADING}`}>
        {people.length === 1 ? '1 person wants' : `${people.length} people want`} to join
      </h3>
      <ul>
        {people.slice(0, SHOWN_PEOPLE).map(({ id, name, email }) => (
          <li key={id} className="flex items-center gap-3 py-1.75">
            <span
              aria-hidden="true"
              className="grid size-9.5 shrink-0 place-items-center rounded-full bg-white font-bold text-brand"
            >
              {initial(name ?? email)}
            </span>
            <span className="min-w-0 text-[0.9rem] leading-snug font-semibold wrap-anywhere">
              {name}
              <span className="block text-[0.81rem] font-normal text-quiet">{email}</span>
            </span>
          </li>
        ))}
      </ul>
      {more > 0 && <p className="mt-1 text-[0.84rem] text-quiet">and {more} more</p>}
      <Link to={`/organizations/${organizationId}/members`} className={`mt-3.5 ${buttonLook('main')}`}>
        Accept or reject
      </Link>
    </section>
  )
}

function NewestDocuments({
  organizationId,
  newest,
}: {
  organizationId: string
  newest: Document[]
}) {
  const { data: info } = useAIInfo(organizationId)
  const address = `/organizations/${organizationId}/documents`
  return (
    <section data-panel className={SECTION}>
      <h3 className={`mb-3 ${SMALL_HEADING}`}>Documents</h3>
      {info && (
        <p className="mb-3 flex items-baseline gap-2.5 text-[0.94rem]">
          <strong className="font-display text-[2.9rem] leading-none text-brand">
            {info.searchable_documents}
          </strong>
          ready to be searched
        </p>
      )}
      <ul>
        {newest.map(({ id, filename }) => (
          <li key={id}>
            <Link
              to={`${address}/${id}`}
              title={filename}
              className="flex items-center gap-2.5 rounded-sm py-1.5 text-sm hover:text-brand focus-visible:outline-2 focus-visible:outline-brand"
            >
              <Icon name="documents" className="size-5 shrink-0 text-brand" />
              <span className="truncate">{filename}</span>
            </Link>
          </li>
        ))}
      </ul>
      <Link to={address} className={`mt-3.5 ${buttonLook('light')}`}>
        All documents
      </Link>
    </section>
  )
}

/** Only admins and owners invite people. Members do not even add documents, so they have to wait. */
function FirstSteps({ organization: { id, name, my_role } }: { organization: Organization }) {
  const { data: organizations } = useOrganizations()
  const isManager = isAtLeast(my_role, 'admin')
  const mayAdd = isAtLeast(my_role, 'editor')
  return (
    <Columns
      side={
        <div className="max-xl:mt-8">
          <SidePanel label="About this organization">
            {isManager && (
              <div className="mb-6.5 border-b border-brand/20 pb-6.5">
                <OrganizationId organizationId={id} />
              </div>
            )}
            <h3 className={`mb-3 ${SMALL_HEADING}`}>Who sees the documents?</h3>
            <p className="text-sm text-pretty wrap-anywhere text-ink/80">
              Only members of {name}.
              {organizations &&
                organizations.length > 1 &&
                ' Your other organizations have their own documents, chats and members.'}
            </p>
          </SidePanel>
        </div>
      }
    >
      {!mayAdd ? (
        <div className="max-w-130 lg:pt-7">
          <h2 className={HEADING}>There are no documents yet</h2>
          <p className="mb-3.5 text-[0.94rem] text-pretty text-quiet">
            As soon as there are some, you can ask questions about them here. Every answer shows the
            passages it comes from.
          </p>
          <WhoAddsDocuments organizationId={id} />
        </div>
      ) : (
        <div className="lg:pt-7">
          <h2 className={HEADING}>
            {isManager ? `Set up ${name} in three steps` : 'Begin in two steps'}
          </h2>
          <ol className="mt-5">
            <FirstStep
              number={1}
              title="Upload your first documents"
              text="The app reads them and splits them into passages that it can search."
            >
              <DropZone className="mt-4 min-h-37 rounded-2xl lg:min-h-44">
                <strong className="mt-1.5">
                  <span className="pointer-coarse:hidden">
                    Drop files here, or <span className="text-brand underline">choose them</span>
                  </span>
                  <span className="text-brand underline pointer-fine:hidden">Choose files</span>
                </strong>
                <span className="mt-1 text-[0.84rem] text-quiet">{ALLOWED_FILES}</span>
              </DropZone>
            </FirstStep>
            <FirstStep
              number={2}
              title="Ask a question"
              text="Every answer shows the passages it comes from."
            />
            {isManager && (
              <FirstStep
                number={3}
                title={
                  <Link to={`/organizations/${id}/members/invite`} className="hover:underline">
                    Invite your people
                  </Link>
                }
                text="Each person gets a personal link and enters the organization ID once."
              />
            )}
          </ol>
        </div>
      )}
    </Columns>
  )
}

function FirstStep({
  number,
  title,
  text,
  children,
}: {
  number: number
  title: ReactNode
  text: string
  children?: ReactNode
}) {
  return (
    <li className="relative grid grid-cols-[2.4rem_minmax(0,1fr)] gap-3.5 pb-6 not-last:before:absolute not-last:before:top-9.5 not-last:before:bottom-0 not-last:before:left-[1.1rem] not-last:before:w-0.5 not-last:before:bg-brand-tint lg:grid-cols-[2.75rem_minmax(0,1fr)] lg:gap-4.5 lg:pb-8 lg:not-last:before:top-11 lg:not-last:before:left-[1.3rem]">
      <span
        aria-hidden="true"
        className={`grid size-9.5 place-items-center rounded-full font-display text-lg font-bold lg:size-11 ${number === 1 ? 'bg-brand text-white' : 'bg-brand-tint text-brand'}`}
      >
        {number}
      </span>
      <div>
        <h3 className="pt-1.5 font-display text-lg leading-snug font-bold lg:pt-2 lg:text-xl">
          {title}
        </h3>
        <p className="mt-0.5 max-w-130 text-[0.94rem] text-pretty text-quiet">{text}</p>
        {children}
      </div>
    </li>
  )
}

function OrganizationId({ organizationId }: { organizationId: string }) {
  const { data: joining, error } = useJoining(organizationId)
  if (error) return <Problem>{error.message}</Problem>
  return (
    <section>
      <h3 className={`mb-3.5 ${SMALL_HEADING}`}>Your organization ID</h3>
      {joining && <CodeBox code={joining.organization_code} />}
      <p className="mt-3.5 text-sm text-pretty text-ink/80">
        People enter it once, when they join. It is not a password. Send it separately from the
        invitation link.
      </p>
    </section>
  )
}
