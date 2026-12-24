import { useState } from 'react'
import { NavLink, useNavigate } from 'react-router'

import { Problem } from '../../components/fields'
import { Icon, type IconName } from '../../components/Icon'
import { type Conversation, useConversationActions, useConversations } from './queries'

// White on the colored area of a computer, and colored on the white one of a phone.
const ROW =
  'group flex items-center rounded-[0.69rem] pr-1.5 hover:bg-white focus-within:bg-white has-[[aria-current]]:bg-white has-[[aria-current]]:font-semibold in-[dialog]:hover:bg-brand-tint in-[dialog]:focus-within:bg-brand-tint in-[dialog]:has-[[aria-current]]:bg-brand-tint'

/** Your chats in this organization. Nobody else sees them. */
export function ConversationList({
  organizationId,
  activeId,
  onChoose,
}: {
  organizationId: string
  activeId: string | undefined
  onChoose: () => void
}) {
  const navigate = useNavigate()
  const { data: conversations, error: loadError } = useConversations(organizationId)
  const { rename, remove } = useConversationActions(organizationId)
  const [editingId, setEditingId] = useState<string>()
  const error = loadError ?? rename.error ?? remove.error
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
    <nav aria-label="All chats" className="-mx-2.5 space-y-2 text-[0.9rem]">
      {error && <Problem>{error.message}</Problem>}
      {conversations?.length === 0 && <p className="px-3 text-quiet">You have no chats here yet.</p>}
      <ul>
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
            <li key={conversation.id} className={ROW}>
              <NavLink
                to={`/organizations/${organizationId}/chat/${conversation.id}`}
                title={conversation.title}
                onClick={onChoose}
                className="min-w-0 grow truncate rounded-[0.69rem] py-2.75 pl-3 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand"
              >
                {conversation.title}
              </NavLink>
              <RowButton
                label={`Rename ${conversation.title}`}
                icon="pencil"
                disabled={isBusy}
                onClick={() => {
                  resetErrors()
                  setEditingId(conversation.id)
                }}
              />
              <RowButton
                label={`Delete ${conversation.title}`}
                icon="trash"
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

/** A mouse sees it only in the row where it is. On a phone it is always there. */
function RowButton({
  label,
  icon,
  disabled,
  onClick,
}: {
  label: string
  icon: IconName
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
      className="grid size-8 shrink-0 cursor-pointer place-items-center rounded-lg text-quiet group-hover:opacity-100 group-focus-within:opacity-100 group-has-[[aria-current]]:opacity-100 hover:bg-brand/10 hover:text-brand focus-visible:outline-2 focus-visible:outline-brand pointer-fine:opacity-0"
    >
      <Icon name={icon} className="size-4.5" />
    </button>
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
  const button =
    'cursor-pointer rounded-sm font-semibold text-brand hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'
  return (
    <form
      className="rounded-[0.69rem] bg-white p-3 in-[dialog]:bg-brand-tint"
      onSubmit={(event) => {
        event.preventDefault()
        const next = String(new FormData(event.currentTarget).get('title')).trim()
        if (next) onSave(next)
      }}
      onKeyDown={(event) => {
        if (event.key !== 'Escape') return
        event.preventDefault() // on a phone, it would also close the list
        onCancel()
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
        className="h-10 w-full rounded-lg bg-brand-tint px-3 focus:outline-2 focus:outline-brand in-[dialog]:bg-white"
      />
      <div className="mt-2.5 flex gap-4 px-0.5">
        <button type="submit" disabled={isBusy} className={button}>
          Save
        </button>
        <button type="button" className={button} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  )
}
