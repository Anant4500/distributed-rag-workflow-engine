import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router'

import { CitedText, SourceList } from '../components/Sources'
import { ErrorNote } from '../components/ui'
import { AINotice } from '../features/chat/AINotice'
import { ConversationList } from '../features/chat/ConversationList'
import { modelName } from '../features/chat/providers'
import { QuestionForm } from '../features/chat/QuestionForm'
import {
  type AIInfo,
  type ChatMessage,
  useAIInfo,
  useAsk,
  useCreateConversation,
  useMessages,
} from '../features/chat/queries'

export function ChatPage() {
  const { organizationId = '', conversationId } = useParams()
  const { data: info, error } = useAIInfo(organizationId)
  if (error) return <ErrorNote>{error.message}</ErrorNote>
  if (!info) return <p className="text-sm text-slate-500">Loading…</p>

  return (
    <div className="space-y-4 md:flex md:min-h-0 md:grow md:flex-col">
      <PrivacyNotice info={info} />
      {/* minmax(0, …) keeps long titles and words from making the page wider than the screen. */}
      <div className="grid grid-cols-[minmax(0,1fr)] gap-6 md:min-h-72 md:grow md:basis-0 md:grid-cols-[16rem_minmax(0,1fr)] md:grid-rows-[minmax(0,1fr)]">
        <ConversationList
          key={organizationId}
          organizationId={organizationId}
          activeId={conversationId}
        />
        {/* `key` resets the text field and errors when switching conversation. */}
        <Thread
          key={`${organizationId}/${conversationId ?? 'new'}`}
          organizationId={organizationId}
          conversationId={conversationId}
          info={info}
        />
      </div>
    </div>
  )
}

function PrivacyNotice({ info }: { info: AIInfo }) {
  return (
    <div className="space-y-2 text-sm">
      <AINotice
        info={info}
        subject="Questions and answers"
        usesBackup
        testMode="Answers only quote the passages that fit best."
      />
      <p className="text-slate-500">
        Searching {info.searchable_documents} document(s).
        {info.excluded_documents > 0 &&
          ` ${info.excluded_documents} not searched, because external AI is not allowed for them or they need to be processed again.`}{' '}
        Each question is answered on its own, without the earlier messages.
      </p>
    </div>
  )
}

function Thread({
  organizationId,
  conversationId,
  info,
}: {
  organizationId: string
  conversationId: string | undefined
  info: AIInfo
}) {
  const navigate = useNavigate()
  const { data: messages, error, isLoading } = useMessages(organizationId, conversationId)
  const create = useCreateConversation(organizationId)
  const ask = useAsk(organizationId)
  const [question, setQuestion] = useState('')
  // Set when a new conversation was created but its first question failed, so that trying again
  // does not create a second one.
  const [createdId, setCreatedId] = useState<string>()
  const isBusy = create.isPending || ask.isPending
  const actionError = create.error ?? ask.error

  // Show the newest part when a chat is opened and after each question or answer. "nearest" does
  // not scroll if it is already visible, and shows the beginning of a long answer.
  const newest = useRef<HTMLDivElement>(null)
  const thread = useRef<HTMLElement>(null)
  const exchanges = inPairs(messages ?? [])
  const hasPending = isBusy || actionError !== null
  useEffect(() => {
    if (!newest.current) return
    newest.current.scrollIntoView({ block: 'nearest' })
    thread.current?.scrollIntoView({ block: 'nearest' }) // on a phone: show the question box too
  }, [exchanges.length, isBusy, actionError])

  if (error) return <ErrorNote>{error.message}</ErrorNote>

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

  return (
    <section
      ref={thread}
      className="flex max-h-[85dvh] flex-col rounded-xl border border-slate-200 bg-white shadow-sm md:max-h-none"
    >
      {/* Only this part scrolls. `tabIndex`: so that the arrow keys work here too. */}
      <div
        role="log"
        aria-label="Messages"
        tabIndex={0}
        className="min-h-0 grow space-y-4 overflow-y-auto rounded-t-xl p-6 focus-visible:outline-2 focus-visible:outline-blue-600 md:overscroll-contain"
      >
        {isLoading && <p className="text-sm text-slate-500">Loading…</p>}
        {!conversationId && !isBusy && (
          <p className="text-sm text-slate-500">
            Ask a question about this organization&apos;s documents.
          </p>
        )}
        {exchanges.map((exchange, index) => (
          <div
            key={exchange[0].id}
            ref={!hasPending && index === exchanges.length - 1 ? newest : undefined}
            className={EXCHANGE}
          >
            {exchange.map((message) => (
              <MessageItem key={message.id} message={message} />
            ))}
          </div>
        ))}
        {hasPending && (
          <div ref={newest} className={EXCHANGE}>
            {isBusy && (
              <>
                <p className="ml-auto w-fit max-w-prose rounded-xl bg-slate-900 px-4 py-2 text-sm break-words whitespace-pre-wrap text-white">
                  {question}
                </p>
                <p className="text-sm text-slate-500">Searching the documents…</p>
              </>
            )}
            {actionError && <ErrorNote>{actionError.message}</ErrorNote>}
          </div>
        )}
      </div>
      <QuestionForm
        info={info}
        question={question}
        onChange={setQuestion}
        onSubmit={() => void submit()}
        isBusy={isBusy}
      />
    </section>
  )
}

const EXCHANGE = 'scroll-my-4 space-y-4'

/** A question and its answer are always stored together. */
function inPairs(messages: ChatMessage[]): ChatMessage[][] {
  return messages.flatMap((_, index) => (index % 2 ? [] : [messages.slice(index, index + 2)]))
}

function MessageItem({ message }: { message: ChatMessage }) {
  if (message.role === 'user') {
    return (
      <p className="ml-auto w-fit max-w-prose rounded-xl bg-slate-900 px-4 py-2 text-sm break-words whitespace-pre-wrap text-white">
        {message.content}
      </p>
    )
  }

  return (
    <div className="max-w-prose space-y-3 text-sm">
      <CitedText text={message.content} owner={message.id} citations={message.citations} />
      {message.author && <AuthorLine author={message.author} />}
      <SourceList owner={message.id} citations={message.citations} />
    </div>
  )
}

function AuthorLine({ author }: { author: NonNullable<ChatMessage['author']> }) {
  const isTest = author.provider === 'fake'
  return (
    <p className="text-xs text-slate-500">
      {author.reused ? 'Reused answer from' : isTest ? 'Answered in' : 'Answered by'}{' '}
      {isTest ? 'test mode' : modelName(author.model)}
      {author.fallback_from && `, because ${modelName(author.fallback_from)} was not available`}
      {author.check_failed && (
        <span className="text-amber-700">
          {' '}
          · Not double-checked. Please compare it with the sources.
        </span>
      )}
    </p>
  )
}
