import { useId, useState } from 'react'

import { buttonLook } from '../../components/buttonLook'
import { Confirm } from '../../components/Confirm'
import { Problem } from '../../components/fields'
import { Icon } from '../../components/Icon'
import { Switch } from '../../components/Switch'
import { type Color, COLORS } from '../../colors'
import { CodeBox } from './CodeBox'
import { PART } from './headings'
import { useJoining, useJoiningActions } from './joining'
import { type Organization, useChangeColor } from './queries'

/** The ID that people enter once to join, for owners and admins. Only owners can change it. */
export function JoiningSettings({
  organizationId,
  isOwner,
}: {
  organizationId: string
  isOwner: boolean
}) {
  const { data: joining, error } = useJoining(organizationId)
  const { replaceId, setOpen } = useJoiningActions(organizationId)
  const [isReplacing, setIsReplacing] = useState(false)
  const id = useId()

  if (error) return <Problem>{error.message}</Problem>
  if (!joining) return null
  return (
    <>
      <section>
        <h2 className={`mb-3.5 ${PART}`}>Organization ID</h2>
        <CodeBox code={joining.organization_code} />
        <p className="mt-3.5 text-sm leading-normal text-pretty text-ink/80">
          People enter it once, when they join. It is not a password.
          {isOwner && ' Replace it if too many people know it.'}
        </p>
        {isOwner && (
          <button
            type="button"
            onClick={() => {
              replaceId.reset()
              setIsReplacing(true)
            }}
            className={`mt-3.5 w-full ${buttonLook('light')}`}
          >
            Replace the ID
          </button>
        )}
        {isReplacing && (
          <Confirm
            title="Replace the organization ID?"
            action="Replace the ID"
            isBusy={replaceId.isPending}
            error={replaceId.error}
            onConfirm={() => replaceId.mutate(undefined, { onSuccess: () => setIsReplacing(false) })}
            onClose={() => setIsReplacing(false)}
          >
            <p>
              The old one stops working at once. People with an open invitation need the new one as
              well. Members notice nothing.
            </p>
          </Confirm>
        )}
      </section>
      <section>
        {isOwner ? (
          <div className="flex items-center gap-3">
            <h2 id={id} className="grow text-[0.94rem] leading-[1.35] font-semibold">
              People without an invitation may ask to join
            </h2>
            <Switch
              isOn={joining.is_open}
              labelledBy={id}
              disabled={setOpen.isPending}
              onClick={() => setOpen.mutate(!joining.is_open)}
            />
          </div>
        ) : (
          <p className="text-sm text-ink/80">
            {joining.is_open
              ? 'People without an invitation may ask to join.'
              : 'Only people with an invitation can join.'}
          </p>
        )}
        {setOpen.error && (
          <div className="mt-3">
            <Problem>{setOpen.error.message}</Problem>
          </div>
        )}
      </section>
    </>
  )
}

const NAMES: Record<Color, string> = {
  green: 'Green',
  blue: 'Blue',
  berry: 'Berry',
  ochre: 'Ochre',
  teal: 'Teal',
  violet: 'Violet',
  rust: 'Rust',
  olive: 'Olive',
}

/** For owners. Everybody in the organization sees the color. */
export function ColorChoice({ organization }: { organization: Organization }) {
  const change = useChangeColor(organization.id)
  // The new color is marked at once, and not only after the answer of the server.
  const current = change.isPending ? change.variables : organization.color
  return (
    <section>
      <fieldset disabled={change.isPending}>
        <legend className={`mb-1 ${PART}`}>Color</legend>
        <p className="mb-3.5 text-sm text-ink/80">Everybody in this organization sees it.</p>
        <div className="grid max-w-81 grid-cols-8 justify-items-center">
          {COLORS.map((color) => (
            <label
              key={color}
              data-color={color}
              title={NAMES[color]}
              className="grid size-6.5 cursor-pointer sm:size-7.75 place-items-center rounded-full bg-brand text-white has-checked:outline-2 has-checked:outline-offset-2 has-checked:outline-brand has-focus-visible:outline-3 has-focus-visible:outline-offset-3 has-focus-visible:outline-ink"
            >
              <input
                type="radio"
                name="color"
                value={color}
                checked={color === current}
                onChange={() => change.mutate(color)}
                className="sr-only"
              />
              <span className="sr-only">{NAMES[color]}</span>
              {color === current && <Icon name="check" className="size-4.5 stroke-[2.6]" />}
            </label>
          ))}
        </div>
      </fieldset>
      {change.error && (
        <div className="mt-3">
          <Problem>{change.error.message}</Problem>
        </div>
      )}
    </section>
  )
}

export function RolesExplained() {
  return (
    <section>
      <h2 className={`mb-3.5 ${PART}`}>What each role can do</h2>
      <div className="space-y-2.25 text-sm leading-[1.45] text-pretty text-ink/80">
        <p>
          <strong className="text-ink">Members</strong> ask questions, read documents and start
          workflows.
        </p>
        <p>
          <strong className="text-ink">Editors</strong> also add and delete documents.
        </p>
        <p>
          <strong className="text-ink">Admins</strong> also invite members, decide who joins, allow
          external AI and see the analytics.
        </p>
        <p>
          <strong className="text-ink">Owners</strong> also change roles, invite editors and admins,
          replace the ID and choose the color.
        </p>
      </div>
    </section>
  )
}
