import { useState } from 'react'
import { NavLink, useNavigate } from 'react-router'

import { ErrorNote } from '../../components/ui'
import { type Conversation, useConversationActions, useConversations } from './queries'

const row = (isActive: boolean) =>
  `rounded-lg ${isActive ? 'bg-slate-200 font-medium' : 'text-slate-600 hover:bg-slate-100'}`

const newChatLink = ({ isActive }: { isActive: boolean }) => `block px-3 py-2 ${row(isActive)}`

/** Your chats in this organization. On a phone, the list is closed until you open it. */
export function ConversationList({
  organizationId,
  activeId,
}: {
  organizationId: string
  activeId: string | undefined
}) {
  const navigate = useNavigate()
  const { data: conversations } = useConversations(organizationId)
  const { rename, remove } = useConversationActions(organizationId)
  const [isOpen, setIsOpen] = useState(false) // only matters on a phone
  const [editingId, setEditingId] = useState<string>()
  const error = rename.error ?? remove.error
  const isBusy = rename.isPending || remove.isPending

  function resetErrors() {
    rename.reset()
    remove.reset()
  }

  function removeConversation({ id, title }: Conversation) {
    if (!window.confirm(`Permanently delete the chat "${title}" and all its messages?`)) return
    resetErrors()
    remove.mutate(id, {
      onSuccess: () => {
        if (id === activeId) void navigate(`/organizations/${organizationId}/chat`)
      },
    })
  }

  return (
    <nav
      aria-label="Conversations"
      className="space-y-1 text-sm md:overflow-y-auto md:overscroll-contain"
    >
      <NavLink
        to={`/organizations/${organizationId}/chat`}
        end
        className={newChatLink}
        onClick={() => setIsOpen(false)}
      >
        + New chat
      </NavLink>
      {conversations && conversations.length > 0 && (
        <button
          type="button"
          aria-expanded={isOpen}
          aria-controls="conversation-list"
          className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-left md:hidden"
          onClick={() => setIsOpen(!isOpen)}
        >
          {isOpen ? 'Hide your chats' : `Show your chats (${conversations.length})`}
        </button>
      )}
      {error && <ErrorNote>{error.message}</ErrorNote>}
      <ul id="conversation-list" className={`space-y-1 md:block ${isOpen ? '' : 'hidden'}`}>
        {conversations?.map((conversation) =>
          conversation.id === editingId ? (
            <li key={conversation.id}>
              <RenameForm
                title={conversation.title}
                isBusy={isBusy}
                onCancel={() => setEditingId(undefined)}
                onSave={(title) => {
                  resetErrors()
                  rename.mutate(
                    { conversationId: conversation.id, title },
                    { onSuccess: () => setEditingId(undefined) },
                  )
                }}
              />
            </li>
          ) : (
            <li
              key={conversation.id}
              className={`flex items-center pr-1 ${row(conversation.id === activeId)}`}
            >
              <NavLink
                to={`/organizations/${organizationId}/chat/${conversation.id}`}
                title={conversation.title}
                className="min-w-0 grow truncate py-2 pl-3"
                onClick={() => setIsOpen(false)}
              >
                {conversation.title}
              </NavLink>
              <IconButton
                label={`Rename ${conversation.title}`}
                path="M4 20h4L19 9l-4-4L4 16v4zM13 7l4 4"
                disabled={isBusy}
                onClick={() => {
                  resetErrors()
                  setEditingId(conversation.id)
                }}
              />
              <IconButton
                label={`Delete ${conversation.title}`}
                path="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"
                disabled={isBusy}
                onClick={() => removeConversation(conversation)}
              />
            </li>
          ),
        )}
      </ul>
    </nav>
  )
}

function RenameForm({
  title,
  isBusy,
  onSave,
  onCancel,
}: {
  title: string
  isBusy: boolean
  onSave: (title: string) => void
  onCancel: () => void
}) {
  return (
    <form
      className="space-y-2 rounded-lg border border-slate-300 bg-white p-2"
      onSubmit={(event) => {
        event.preventDefault()
        const next = String(new FormData(event.currentTarget).get('title')).trim()
        if (next) onSave(next)
      }}
      onKeyDown={(event) => {
        if (event.key === 'Escape') onCancel()
      }}
    >
      <input
        name="title"
        aria-label="New name of the chat"
        defaultValue={title}
        maxLength={100}
        required
        autoFocus
        onFocus={(event) => event.target.select()}
        className="w-full rounded border border-slate-300 px-2 py-1 focus:outline-2 focus:outline-blue-600"
      />
      <div className="flex gap-3">
        <button type="submit" disabled={isBusy} className="text-blue-700 hover:underline">
          Save
        </button>
        <button type="button" className="text-slate-600 hover:underline" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  )
}

function IconButton({
  label,
  path,
  disabled,
  onClick,
}: {
  label: string
  path: string
  disabled: boolean
  onClick: () => void
}) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={onClick}
      className="shrink-0 rounded p-2 text-slate-500 hover:bg-slate-300 hover:text-slate-900 disabled:opacity-50 md:p-1"
    >
      <svg
        aria-hidden="true"
        viewBox="0 0 24 24"
        className="size-4"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d={path} />
      </svg>
    </button>
  )
}
