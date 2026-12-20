import { type FormEvent, useState } from 'react'
import { NavLink, useNavigate, useParams } from 'react-router'

import { Button, Card, ErrorNote } from '../components/ui'
import {
  type AIInfo,
  type ChatMessage,
  type Citation,
  useAIInfo,
  useAsk,
  useConversations,
  useCreateConversation,
  useMessages,
} from '../features/chat/queries'

const PROVIDER_NAMES: Record<string, string> = { gemini: 'Google' }

export function ChatPage() {
  const { organizationId = '', conversationId } = useParams()
  const { data: info, error } = useAIInfo(organizationId)
  const { data: conversations } = useConversations(organizationId)
  if (error) return <ErrorNote>{error.message}</ErrorNote>
  if (!info) return <p className="text-sm text-slate-500">Loading…</p>

  return (
    <div className="space-y-6">
      <PrivacyNotice info={info} />
      <div className="grid gap-6 md:grid-cols-[14rem_1fr]">
        <nav aria-label="Conversations" className="space-y-1 text-sm">
          <NavLink to={`/organizations/${organizationId}/chat`} end className={conversationLink}>
            + New chat
          </NavLink>
          {conversations?.map((conversation) => (
            <NavLink
              key={conversation.id}
              to={`/organizations/${organizationId}/chat/${conversation.id}`}
              className={conversationLink}
            >
              {conversation.title}
            </NavLink>
          ))}
        </nav>
        {/* `key` resets the text field and errors when switching conversation. */}
        <Thread
          key={`${organizationId}/${conversationId ?? 'new'}`}
          organizationId={organizationId}
          conversationId={conversationId}
        />
      </div>
    </div>
  )
}

const conversationLink = ({ isActive }: { isActive: boolean }) =>
  `block truncate rounded-lg px-3 py-2 ${isActive ? 'bg-slate-200 font-medium' : 'text-slate-600 hover:bg-slate-100'}`

function PrivacyNotice({ info }: { info: AIInfo }) {
  const provider = PROVIDER_NAMES[info.provider] ?? info.provider
  return (
    <div className="space-y-3 text-sm">
      {info.is_free_tier && (
        <div role="note" className="rounded-lg border border-amber-300 bg-amber-50 p-4 text-amber-950">
          <p className="font-semibold">Do not enter confidential or personal information.</p>
          <p className="mt-1">
            Questions and answers here use the free tier of {provider}. {provider} may use your
            questions, the document passages sent with them, and the answers to improve its
            products, and people may review them.
          </p>
        </div>
      )}
      {info.is_external && !info.is_free_tier && (
        <p role="note" className="rounded-lg border border-slate-200 bg-white p-4">
          Your questions and passages from allowed documents are sent to {provider}.
        </p>
      )}
      {!info.is_external && (
        <p role="note" className="rounded-lg border border-slate-200 bg-white p-4 text-slate-600">
          Test mode: no AI model is connected, and nothing leaves this server. Answers only quote
          the passages that fit best.
        </p>
      )}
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
}: {
  organizationId: string
  conversationId: string | undefined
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

  if (error) return <ErrorNote>{error.message}</ErrorNote>

  async function submit(event: FormEvent) {
    event.preventDefault()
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
    <Card>
      <div className="space-y-4" aria-live="polite">
        {isLoading && <p className="text-sm text-slate-500">Loading…</p>}
        {!conversationId && !isBusy && (
          <p className="text-sm text-slate-500">
            Ask a question about this organization&apos;s documents.
          </p>
        )}
        {messages?.map((message) => (
          <MessageItem key={message.id} message={message} />
        ))}
        {isBusy && (
          <>
            <p className="ml-auto w-fit max-w-prose rounded-xl bg-slate-900 px-4 py-2 text-sm text-white">
              {question}
            </p>
            <p className="text-sm text-slate-500">Searching the documents…</p>
          </>
        )}
        {actionError && <ErrorNote>{actionError.message}</ErrorNote>}
      </div>
      <form className="mt-6 flex items-end gap-3" onSubmit={(event) => void submit(event)}>
        <label className="grow space-y-1">
          <span className="text-sm font-medium text-slate-700">Your question</span>
          <textarea
            rows={2}
            maxLength={2000}
            required
            value={question}
            disabled={isBusy}
            onChange={(event) => setQuestion(event.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-2 focus:outline-blue-600"
          />
        </label>
        <Button type="submit" disabled={isBusy}>
          Ask
        </Button>
      </form>
    </Card>
  )
}

const citationId = (message: ChatMessage, number: number) => `source-${message.id}-${number}`

function MessageItem({ message }: { message: ChatMessage }) {
  if (message.role === 'user') {
    return (
      <p className="ml-auto w-fit max-w-prose rounded-xl bg-slate-900 px-4 py-2 text-sm break-words whitespace-pre-wrap text-white">
        {message.content}
      </p>
    )
  }

  function openSource(number: number) {
    const source = document.getElementById(citationId(message, number))
    if (source instanceof HTMLDetailsElement) {
      source.open = true
      source.scrollIntoView({ block: 'nearest' })
    }
  }

  const numbers = new Set(message.citations.map((citation) => citation.number))
  return (
    <div className="max-w-prose space-y-3 text-sm">
      <p className="break-words whitespace-pre-wrap">
        {/* Plain text only: the answer is never interpreted as HTML. */}
        {message.content.split(/(\[\d+\])/).map((part, index) => {
          const number = Number(/^\[(\d+)\]$/.exec(part)?.[1])
          return numbers.has(number) ? (
            <button
              key={index}
              type="button"
              aria-label={`Show source ${number}`}
              className="text-blue-700 hover:underline"
              onClick={() => openSource(number)}
            >
              {part}
            </button>
          ) : (
            part
          )
        })}
      </p>
      {message.citations.map((citation) => (
        <Source key={citation.number} id={citationId(message, citation.number)} citation={citation} />
      ))}
    </div>
  )
}

function Source({ id, citation }: { id: string; citation: Citation }) {
  return (
    <details id={id} className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
      <summary className="cursor-pointer text-slate-700">
        [{citation.number}] {citation.filename ?? 'Deleted document'}
        {citation.page_number !== null && `, page ${citation.page_number}`}
      </summary>
      <p className="mt-2 break-words whitespace-pre-wrap text-slate-600">
        {citation.snippet ?? 'This passage is no longer available.'}
      </p>
    </details>
  )
}
