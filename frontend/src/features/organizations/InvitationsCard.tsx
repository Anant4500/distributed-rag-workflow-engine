import { useState } from 'react'

import { CopyButton } from '../../components/CopyButton'
import { Button, Card, ErrorNote, Select, TextArea } from '../../components/ui'
import {
  type Invitation,
  invitationLink,
  type Invited,
  useInvitations,
  useJoiningActions,
} from './joining'

const PROBLEMS: Record<Exclude<Invited['result'], 'invited'>, string> = {
  already_member: 'is a member already',
  already_invited: 'was invited by an owner already',
  not_an_email: 'is not an email address',
}

/** Inviting people, their new links, and the invitations that are still open. */
export function InvitationsCard({
  organizationId,
  isOwner,
}: {
  organizationId: string
  isOwner: boolean
}) {
  const { data: invitations, error } = useInvitations(organizationId)
  const { invite, renew, cancel } = useJoiningActions(organizationId)
  // The server keeps only the hash of a link, so this is the only place where it can be copied.
  const [results, setResults] = useState<Invited[]>([])
  const actionError = invite.error ?? renew.error ?? cancel.error

  function reset() {
    invite.reset()
    renew.reset()
    cancel.reset()
  }

  return (
    <Card>
      <h2 className="text-lg font-semibold">Invite people</h2>
      <form
        className="mt-3 space-y-3"
        onSubmit={(event) => {
          event.preventDefault()
          reset()
          const form = event.currentTarget
          const data = new FormData(form)
          invite.mutate(
            {
              emails: String(data.get('emails')).split(/[\n,;]+/),
              role: data.get('role') === 'admin' ? 'admin' : 'member',
            },
            {
              onSuccess: (created) => {
                setResults(created)
                form.reset()
              },
            },
          )
        }}
      >
        <TextArea
          label="Email addresses"
          name="emails"
          rows={3}
          hint="One per line, up to 500 at once. Each person gets a personal link that works once, for 7 days."
          required
        />
        <div className="flex flex-wrap items-center gap-3">
          {isOwner && (
            <Select name="role" aria-label="Role">
              <option value="member">member</option>
              <option value="admin">admin</option>
            </Select>
          )}
          <Button type="submit" disabled={invite.isPending}>
            {invite.isPending ? 'Please wait…' : 'Create links'}
          </Button>
        </div>
      </form>
      <div className="mt-3 empty:hidden">
        {actionError && <ErrorNote>{actionError.message}</ErrorNote>}
      </div>
      {results.length > 0 && <NewLinks results={results} onClose={() => setResults([])} />}
      {error && <ErrorNote>{error.message}</ErrorNote>}
      {!!invitations?.length && (
        <>
          <h3 className="mt-6 font-medium">Open invitations ({invitations.length})</h3>
          <ul className="max-h-96 divide-y divide-slate-100 overflow-y-auto">
            {invitations.map((invitation) => (
              <li key={invitation.id} className="flex flex-wrap items-center gap-3 py-3 text-sm">
                <div className="min-w-0 grow basis-56">
                  <p className="break-words">
                    {invitation.email}{' '}
                    {invitation.role !== 'member' && (
                      <span className="text-slate-500">({invitation.role})</span>
                    )}
                  </p>
                  <p className="text-slate-500">
                    Invited by {invitation.invited_by_email ?? 'a former user'}
                  </p>
                </div>
                <State invitation={invitation} />
                {invitation.can_manage && (
                  <>
                    <button
                      type="button"
                      aria-label={`New link for ${invitation.email}`}
                      className="text-blue-700 hover:underline disabled:opacity-50"
                      disabled={renew.isPending}
                      onClick={() => {
                        reset()
                        renew.mutate(invitation.id, { onSuccess: (link) => setResults([link]) })
                      }}
                    >
                      New link
                    </button>
                    <button
                      type="button"
                      aria-label={`Cancel the invitation of ${invitation.email}`}
                      className="text-red-700 hover:underline disabled:opacity-50"
                      disabled={cancel.isPending}
                      onClick={() => {
                        if (!window.confirm(`Cancel the invitation of ${invitation.email}?`)) return
                        reset()
                        setResults(results.filter((result) => result.email !== invitation.email))
                        cancel.mutate(invitation.id)
                      }}
                    >
                      Cancel
                    </button>
                  </>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  )
}

function State({ invitation }: { invitation: Invitation }) {
  if (invitation.state === 'locked') {
    return (
      <span
        title="A wrong organization ID was entered 5 times"
        className="rounded-full bg-red-100 px-2 py-0.5 text-xs text-red-800"
      >
        Locked
      </span>
    )
  }
  if (invitation.state === 'expired') {
    return (
      <span className="rounded-full bg-slate-200 px-2 py-0.5 text-xs text-slate-700">Expired</span>
    )
  }
  return (
    <span className="text-slate-500">
      until {new Date(invitation.expires_at).toLocaleDateString()}
    </span>
  )
}

function NewLinks({ results, onClose }: { results: Invited[]; onClose: () => void }) {
  const links = results.flatMap(({ email, secret }) =>
    secret ? [{ email, link: invitationLink(secret) }] : [],
  )
  const problems = results.flatMap(({ email, result }) =>
    result === 'invited' ? [] : [{ email, problem: PROBLEMS[result] }],
  )
  return (
    <section
      aria-label="New links"
      className="mt-4 space-y-3 rounded-lg border border-amber-300 bg-amber-50 p-4 text-sm"
    >
      {links.length > 0 && (
        <>
          <p>
            <strong>Copy the {links.length === 1 ? 'link' : 'links'} now.</strong> They are not
            shown again. Send each person their own link, and the organization ID{' '}
            <strong>in another way</strong>, for example by phone. Together in one message, they
            protect nothing.
          </p>
          <ul className="max-h-72 divide-y divide-amber-200 overflow-y-auto">
            {links.map(({ email, link }) => (
              <li key={email} className="flex items-center gap-3 py-2">
                <span className="min-w-0 grow">
                  <span className="block break-words">{email}</span>
                  <span className="block truncate text-xs text-slate-600">{link}</span>
                </span>
                <CopyButton text={link} label="Copy" what={`the link for ${email}`} />
              </li>
            ))}
          </ul>
        </>
      )}
      {problems.length > 0 && (
        <ul className="space-y-1 text-red-800">
          {problems.map(({ email, problem }) => (
            <li key={email} className="break-words">
              “{email}” {problem}.
            </li>
          ))}
        </ul>
      )}
      <div className="flex gap-6">
        {links.length > 1 && (
          <CopyButton
            text={links.map(({ email, link }) => `${email}\t${link}`).join('\n')}
            label="Copy all"
          />
        )}
        <button type="button" className="text-sm text-slate-700 hover:underline" onClick={onClose}>
          Close
        </button>
      </div>
    </section>
  )
}
