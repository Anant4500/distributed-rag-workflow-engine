import { useId, useState } from 'react'

import { buttonLook } from '../../components/buttonLook'
import { CopyButton, CopyIcon } from '../../components/CopyButton'
import { Problem } from '../../components/fields'
import { CodeBox } from './CodeBox'
import { invitationLink, type Invited, useJoining, useJoiningActions } from './joining'

const MOST = 500 // at once, the same as on the server

/** Addresses for new links. `onCreated` gets the links, which the server shows only once. */
export function InviteForm({
  organizationId,
  isOwner,
  onCreated,
}: {
  organizationId: string
  isOwner: boolean
  onCreated: (created: Invited[]) => void
}) {
  const { invite } = useJoiningActions(organizationId)
  const [text, setText] = useState('')
  const [role, setRole] = useState<'member' | 'admin'>('member')
  const id = useId()
  const emails = [...new Set(text.split(/[\n,;]+/).map((entry) => entry.trim()))].filter(Boolean)
  const isTooMany = emails.length > MOST
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        if (emails.length && !isTooMany) invite.mutate({ emails, role }, { onSuccess: onCreated })
      }}
    >
      <label htmlFor={`${id}-emails`} className="mb-1.75 block text-[0.9rem] font-bold">
        Email addresses{' '}
        <span className="text-[0.84rem] font-normal text-quiet">One per line, up to {MOST}</span>
      </label>
      <textarea
        id={`${id}-emails`}
        rows={4}
        required
        spellCheck={false}
        value={text}
        onChange={(event) => setText(event.target.value)}
        className="block field-sizing-content max-h-80 min-h-29.5 w-full resize-none rounded-[0.875rem] bg-brand-tint px-4 py-3.25 text-[0.9rem] leading-[1.75] outline-none focus:outline-2 focus:outline-brand in-data-panel:bg-white"
      />
      {isOwner && (
        <fieldset className="mt-4.5">
          <legend className="mb-1.75 text-[0.9rem] font-bold">Role</legend>
          <div className="grid grid-cols-2 rounded-[0.81rem] bg-brand-tint p-1 text-[0.9rem] in-data-panel:bg-white">
            {(['member', 'admin'] as const).map((value) => (
              <label
                key={value}
                className="grid h-9.5 cursor-pointer place-items-center rounded-[0.63rem] font-semibold text-quiet has-checked:bg-brand has-checked:text-white has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-brand"
              >
                <input
                  type="radio"
                  name="role"
                  value={value}
                  checked={role === value}
                  onChange={() => setRole(value)}
                  className="sr-only"
                />
                {value === 'member' ? 'Member' : 'Admin'}
              </label>
            ))}
          </div>
        </fieldset>
      )}
      <p className="mt-3.5 text-sm leading-normal text-pretty text-ink/80">
        Each person gets a personal link. It works once, for 7 days, and only together with the
        organization ID.
      </p>
      {(invite.error || isTooMany) && (
        <div className="mt-3.5">
          <Problem>{invite.error?.message ?? `At most ${MOST} at once are possible.`}</Problem>
        </div>
      )}
      <button
        type="submit"
        disabled={!emails.length || isTooMany || invite.isPending}
        className={`mt-4 w-full ${buttonLook('main')}`}
      >
        {invite.isPending
          ? 'Please wait…'
          : emails.length > 1
            ? `Create ${emails.length} links`
            : 'Create the link'}
      </button>
    </form>
  )
}

const PROBLEMS: Record<Exclude<Invited['result'], 'invited'>, string> = {
  already_member: 'is a member already',
  already_invited: 'was invited by an owner already',
  not_an_email: 'is not an email address',
}

/** The only place where new links can be copied, because the server keeps only their hashes. */
export function NewLinks({
  organizationId,
  created,
  onDone,
}: {
  organizationId: string
  created: Invited[]
  onDone: () => void
}) {
  const { data: joining } = useJoining(organizationId)
  const links = created.flatMap(({ email, secret }) =>
    secret ? [{ email, link: invitationLink(secret) }] : [],
  )
  const problems = created.flatMap(({ email, result }) =>
    result === 'invited' ? [] : [{ email, problem: PROBLEMS[result] }],
  )
  return (
    <>
      {links.length > 0 && (
        <>
          <p
            role="note"
            className="rounded-[0.875rem] bg-notice px-3.75 py-3.25 text-[0.86rem] leading-normal text-pretty text-notice-ink"
          >
            <strong>Copy the {links.length === 1 ? 'link' : 'links'} now.</strong> They are not shown
            again. Send each person their own link, and the organization ID in another way, for
            example by phone.
          </p>
          <ul aria-label="New links" className="mt-2.5">
            {links.map(({ email, link }) => (
              <li
                key={link}
                className="flex items-center gap-3 border-b border-brand/15 py-2.5 text-[0.9rem]"
              >
                <span className="min-w-0 grow">
                  <strong className="block truncate font-semibold">{email}</strong>
                  <span className="block truncate text-[0.8rem] text-quiet">{link}</span>
                </span>
                <CopyIcon text={link} what={`the link for ${email}`} remembers />
              </li>
            ))}
          </ul>
        </>
      )}
      {problems.length > 0 && (
        <ul className="mt-4 space-y-1 rounded-[0.875rem] bg-danger-tint px-4 py-3 text-[0.86rem] font-semibold text-danger">
          {problems.map(({ email, problem }) => (
            <li key={email} className="wrap-anywhere">
              “{email}” {problem}.
            </li>
          ))}
        </ul>
      )}
      <div className="mt-4 grid auto-cols-fr grid-flow-col gap-2.5">
        {links.length > 1 && (
          <CopyButton
            text={links.map(({ email, link }) => `${email}\t${link}`).join('\n')}
            label="Copy all"
          />
        )}
        <button type="button" onClick={onDone} className={buttonLook('main')}>
          Done
        </button>
      </div>
      {links.length > 0 && joining && (
        <section className="mt-6 border-t border-brand/20 pt-5">
          <h3 className="mb-2.5 text-[0.9rem] font-bold">Send this separately</h3>
          <CodeBox code={joining.organization_code} />
        </section>
      )}
    </>
  )
}
