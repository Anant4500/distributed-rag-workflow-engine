import { type ReactNode, useState } from 'react'
import { useParams } from 'react-router'

import { Problem } from '../components/fields'
import { Loading } from '../components/Loading'
import { Sheet } from '../components/Modal'
import { SourceList } from '../components/Sources'
import { useIsWide } from '../components/useIsWide'
import { ConversationList } from '../features/chat/ConversationList'
import { useAIInfo, useMessages } from '../features/chat/queries'
import { Thread } from '../features/chat/Thread'
import { ActionButton, ActionLink } from '../features/frame/actions'
import { Page } from '../features/frame/Page'

/**
 * Questions and answers. A wide screen shows the sources of an answer next to it, or the list of all
 * chats. A smaller one shows them on top of the page, after somebody asked for them.
 */
export function ChatPage() {
  const { organizationId = '', conversationId } = useParams()
  const { data: info, error } = useAIInfo(organizationId)
  const { data: messages } = useMessages(organizationId, conversationId)
  const isWide = useIsWide()
  const [panel, setPanel] = useState<'chats' | 'sources' | null>(null)
  const [chosen, setChosen] = useState<{ answerId: string; number: number }>()

  // The answer that somebody chose, and otherwise the newest one.
  const answers = messages?.filter((message) => message.citations.length > 0) ?? []
  const answer = answers.find(({ id }) => id === chosen?.answerId) ?? answers.at(-1)
  const showsChats = panel === 'chats'
  const showsSources = !showsChats && (isWide ? conversationId !== undefined : panel !== null)

  let side: { title: string; content: ReactNode } | null = null
  if (showsChats) {
    const content = (
      <ConversationList
        key={organizationId}
        organizationId={organizationId}
        activeId={conversationId}
        onChoose={() => setPanel(null)}
      />
    )
    side = { title: 'All chats', content }
  } else if (showsSources) {
    const content = answer ? (
      <SourceList
        key={answer.id}
        citations={answer.citations}
        shown={chosen?.answerId === answer.id ? chosen : undefined}
      />
    ) : (
      <p className="text-[0.9rem] text-quiet">
        The passages that an answer comes from appear here.
      </p>
    )
    side = { title: 'Sources of this answer', content }
  }

  return (
    <Page
      title="Chat"
      fillsScreen
      actions={
        <>
          <ActionButton
            icon={showsChats ? 'close' : 'history'}
            label="All chats"
            aria-expanded={showsChats}
            isOn={showsChats}
            onClick={() => setPanel(showsChats ? null : 'chats')}
          />
          <ActionLink
            icon="plus"
            label="New chat"
            isMain
            to={`/organizations/${organizationId}/chat`}
          />
        </>
      }
    >
      {error && <Problem>{error.message}</Problem>}
      {!info && !error && <Loading />}
      {info && (
        <div
          className={`flex min-h-0 grow ${side ? 'xl:grid xl:grid-cols-[minmax(0,1fr)_23.25rem] xl:grid-rows-[minmax(0,1fr)] xl:gap-11' : ''}`}
        >
          {/* `key` resets the text field and errors when switching the chat. */}
          <Thread
            key={`${organizationId}/${conversationId ?? 'new'}`}
            organizationId={organizationId}
            conversationId={conversationId}
            info={info}
            shownId={showsSources ? answer?.id : undefined}
            onShowSources={(answerId, number) => {
              setPanel('sources')
              setChosen({ answerId, number: number ?? 0 })
            }}
          />
          {side && isWide && (
            <aside
              aria-label={side.title}
              className="relative overflow-y-auto quiet-scrollbar overscroll-contain rounded-[1.125rem] bg-brand-tint px-6 pt-5.5 pb-6"
            >
              <h2 className="mb-2 font-display text-lg leading-tight font-bold">{side.title}</h2>
              {side.content}
            </aside>
          )}
          {side && !isWide && (
            <Sheet title={side.title} onClose={() => setPanel(null)}>
              {side.content}
            </Sheet>
          )}
        </div>
      )}
    </Page>
  )
}
