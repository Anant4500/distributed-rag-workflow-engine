import { type ReactNode, useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'

import { Problem } from '../../components/fields'
import { Icon } from '../../components/Icon'
import { CitedText } from '../../components/Sources'
import { AINotice } from './AINotice'
import { modelName } from './providers'
import { type AIInfo, type ChatMessage, useAsk, useCreateConversation, useMessages } from './queries'
import { FreeAIWarning, QuestionForm } from './QuestionForm'

/** One chat, or the start of a new one, with the question box. */
export function Thread({
  organizationId,
  conversationId,
  info,
  shownId,
  onShowSources,
}: {
  organizationId: string
  conversationId: string | undefined
  info: AIInfo
  /** The answer whose sources can be seen now. */
  shownId: string | undefined
  onShowSources: (answerId: string, number?: number) => void
}) {
  const navigate = useNavigate()
  const { data: messages, error, isLoading } = useMessages(organizationId, conversationId)
  const create = useCreateConversation(organizationId)
  const ask = useAsk(organizationId)
  // The overview page sends a question along.
  const { state } = useLocation()
  const [sentAlong] = useState<string | undefined>(state?.ask)
  const [question, setQuestion] = useState(sentAlong ?? '')
  // Set when a new conversation was created but its first question failed, so that trying again
  // does not create a second one.
  const [createdId, setCreatedId] = useState<string>()
  const isBusy = create.isPending || ask.isPending
  const actionError = create.error ?? ask.error

  // Show the newest part when a chat is opened and after each question or answer. "nearest" does
  // not scroll if it is already visible, and shows the beginning of a long answer.
  const newest = useRef<HTMLDivElement>(null)
  const exchanges = inPairs(messages ?? [])
  const hasPending = isBusy || actionError !== null
  useEffect(() => {
    newest.current?.scrollIntoView({ block: 'nearest' })
  }, [exchanges.length, isBusy, actionError])

  // It is asked once, and not again when the page is loaded again.
  const isAsked = useRef(false)
  useEffect(() => {
    if (!sentAlong || isAsked.current) return
    isAsked.current = true
    void navigate(`/organizations/${organizationId}/chat`, { replace: true, state: null })
    void submit()
  })

  if (error) {
    return (
      <div className="w-full pt-5.5">
        <Problem>{error.message}</Problem>
      </div>
    )
  }

  async function submit() {
    const text = question.trim()
    if (!text || isBusy) return
    create.reset()
    ask.reset()
    try {
      let id = conversationId ?? createdId
      if (!id) {
        id = (await create.mutateAsync(text.slice(0, 100))).id
        setCreatedId(id)
      }
      await ask.mutateAsync({ conversationId: id, question: text })
      setQuestion('')
      if (!conversationId) void navigate(`/organizations/${organizationId}/chat/${id}`)
    } catch {
      // Shown through `actionError`; the question stays in the field.
    }
  }

  const isStart = !conversationId && !hasPending && !sentAlong
  const form = (
    <QuestionForm
      info={info}
      question={question}
      onChange={setQuestion}
      onSubmit={() => void submit()}
      isBusy={isBusy}
      place={isStart ? 'new chat' : 'chat'}
      hint={<Hint info={info} organizationId={organizationId} warns={!isStart} />}
    />
  )

  if (isStart) {
    return (
      <div className="relative -mx-4.5 -mb-4 flex min-h-0 min-w-0 grow flex-col overflow-y-auto quiet-scrollbar px-4.5 lg:-mb-7.5">
        <div className="m-auto w-full max-w-150 py-6">
          <h2 className="mb-4 font-display text-[1.7rem] leading-tight font-bold tracking-[-0.015em] text-balance lg:mb-5 lg:text-[2.125rem]">
            What do you want to know?
          </h2>
          {form}
          <div className="mt-6.5">
            <AINotice
              info={info}
              subject="Questions and answers"
              usesBackup
              testMode="Answers only quote the passages that fit best."
            />
          </div>
        </div>
      </div>
    )
  }

  return (
    <section
      aria-label="Chat"
      className="@container mx-auto flex min-h-0 w-full max-w-190 min-w-0 grow flex-col xl:max-w-none"
    >
      {/* Only this part scrolls. `tabIndex`: so that the arrow keys work here too. */}
      <div
        role="log"
        aria-label="Messages"
        tabIndex={0}
        className="relative -mx-4.5 min-h-40 grow overflow-x-hidden overflow-y-auto quiet-scrollbar overscroll-contain px-4.5 pt-5 pb-6 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand"
      >
        {/* As wide as the question box below, also if there is a scroll bar. */}
        <div className="w-[100cqw] space-y-9">
          {isLoading && <p className="appears-late text-quiet">Loading…</p>}
          {exchanges.map((exchange, index) => (
            <div
              key={exchange[0]!.id}
              ref={!hasPending && index === exchanges.length - 1 ? newest : undefined}
              className="scroll-my-5"
            >
              {exchange.map((message) =>
                message.role === 'user' ? (
                  <Question key={message.id}>{message.content}</Question>
                ) : (
                  <Answer
                    key={message.id}
                    message={message}
                    isShown={message.id === shownId}
                    onShowSources={(number) => onShowSources(message.id, number)}
                  />
                ),
              )}
            </div>
          ))}
          {hasPending && (
            <div ref={newest} className="scroll-my-5">
              {isBusy && (
                <>
                  <Question>{question}</Question>
                  <p className="text-quiet motion-safe:animate-pulse">Searching the documents…</p>
                </>
              )}
              {actionError && <Problem>{actionError.message}</Problem>}
            </div>
          )}
        </div>
      </div>
      {form}
    </section>
  )
}

/** A question and its answer are always stored together. */
function inPairs(messages: ChatMessage[]): ChatMessage[][] {
  return messages.flatMap((_, index) => (index % 2 ? [] : [messages.slice(index, index + 2)]))
}

function Question({ children }: { children: ReactNode }) {
  return (
    <p className="mb-5.5 ml-auto w-fit max-w-75 rounded-2xl rounded-br-[0.25rem] bg-brand px-4.5 py-3 text-[0.94rem] leading-normal wrap-anywhere whitespace-pre-wrap text-white sm:max-w-107.5">
      {children}
    </p>
  )
}

function Answer({
  message: { content, citations, author },
  isShown,
  onShowSources,
}: {
  message: ChatMessage
  isShown: boolean
  onShowSources: (number?: number) => void
}) {
  // Every answer has sources. The server only sends a text without any if it found no answer.
  if (!citations.length) {
    return (
      <p className="flex max-w-142 gap-3 leading-relaxed">
        <Icon name="nothing" className="mt-0.75 size-5 shrink-0 text-quiet" />
        <span className="min-w-0 wrap-anywhere">{content}</span>
      </p>
    )
  }
  return (
    <div className="max-w-142 text-base leading-[1.62] lg:text-[1.03rem]">
      <CitedText text={content} citations={citations} onShow={onShowSources} />
      <div className="mt-3.75 flex flex-wrap items-center gap-x-3.5 gap-y-2 text-[0.84rem] leading-normal text-quiet">
        <button
          type="button"
          aria-pressed={isShown}
          onClick={() => onShowSources()}
          className="flex h-7.5 cursor-pointer items-center gap-1.75 rounded-[0.56rem] bg-brand-tint px-3 font-semibold text-brand hover:bg-brand/15 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand aria-pressed:bg-brand aria-pressed:text-white"
        >
          <Icon name="documents" className="size-4" />
          {citations.length} {citations.length === 1 ? 'source' : 'sources'}
        </button>
        {author && <AuthorLine author={author} />}
      </div>
    </div>
  )
}

function AuthorLine({ author }: { author: NonNullable<ChatMessage['author']> }) {
  const isTest = author.provider === 'fake'
  return (
    <p>
      {author.reused ? 'Reused answer from' : isTest ? 'Answered in' : 'Answered by'}{' '}
      {isTest ? 'test mode' : modelName(author.model)}
      {author.fallback_from && `, because ${modelName(author.fallback_from)} was not available`}
      {author.check_failed && (
        <strong className="block font-semibold text-notice-ink">
          Not double-checked. Please compare it with the sources.
        </strong>
      )}
    </p>
  )
}

/** What is searched. In an open chat it also warns, because the large note is only at the start. */
function Hint({
  info,
  organizationId,
  warns,
}: {
  info: AIInfo
  organizationId: string
  warns: boolean
}) {
  const { searchable_documents: count, excluded_documents: excluded } = info
  return (
    <>
      {warns && <FreeAIWarning info={info} />}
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
        `${excluded} ${excluded === 1 ? 'is' : 'are'} not searched, because external AI is not allowed for ${excluded === 1 ? 'it' : 'them'} or ${excluded === 1 ? 'it needs' : 'they need'} to be processed again. `}
      Each question is answered on its own, without the earlier messages.
    </>
  )
}
