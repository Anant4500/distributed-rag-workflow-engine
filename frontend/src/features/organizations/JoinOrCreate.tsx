import { useId } from 'react'
import { useNavigate } from 'react-router'

import { buttonLook } from '../../components/buttonLook'
import { Problem } from '../../components/fields'
import { useMyRequestActions, useMyRequests } from './joining'
import { useCreateOrganization } from './queries'

const INPUT =
  'h-12 w-full rounded-[0.81rem] bg-brand-tint px-4 text-[0.94rem] text-ink outline-none placeholder:text-quiet focus:outline-2 focus:outline-offset-1 focus:outline-brand in-data-panel:bg-white in-data-dark:focus:outline-white'
const LABEL = 'mb-1.75 block text-[0.9rem] font-bold'

/**
 * Asking to join without an invitation. `isDark` is for the dark card that people see who are in no
 * organization yet. There, the text above says what the field is for.
 */
export function JoinForm({ isDark = false }: { isDark?: boolean }) {
  const { data: requests } = useMyRequests()
  const { ask } = useMyRequestActions()
  const id = useId()
  // Only until somebody decides, which can happen while this page is open.
  const asked = requests?.find((it) => it.id === ask.data?.id && it.status === 'waiting')
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        const form = event.currentTarget
        ask.mutate(String(new FormData(form).get('code')), { onSuccess: () => form.reset() })
      }}
    >
      <label htmlFor={id} className={isDark ? 'sr-only' : LABEL}>
        Organization ID
      </label>
      <input
        id={id}
        name="code"
        placeholder="For example ACME-7K3P-9QXM"
        autoComplete="off"
        autoCapitalize="characters"
        spellCheck={false}
        maxLength={60}
        required
        className={INPUT}
      />
      <div className="mt-3 empty:hidden">
        {ask.error && <Problem>{ask.error.message}</Problem>}
        {asked && (
          <p role="status" className="text-[0.9rem] font-semibold text-pretty">
            You asked to join {asked.organization_name}. Please wait for the decision.
          </p>
        )}
      </div>
      <button
        type="submit"
        disabled={ask.isPending}
        className={`mt-3 w-full ${buttonLook(isDark ? 'light' : 'main')}`}
      >
        {ask.isPending ? 'Please wait…' : 'Ask to join'}
      </button>
    </form>
  )
}

export function CreateForm({ hasLabel, look }: { hasLabel: boolean; look: 'main' | 'light' }) {
  const create = useCreateOrganization()
  const navigate = useNavigate()
  const id = useId()
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        create.mutate(String(new FormData(event.currentTarget).get('name')), {
          onSuccess: (organization) => void navigate(`/organizations/${organization.id}`),
        })
      }}
    >
      <label htmlFor={id} className={hasLabel ? LABEL : 'sr-only'}>
        Name
      </label>
      <input
        id={id}
        name="name"
        placeholder={hasLabel ? 'For example Harbor Labs' : 'Name, for example Harbor Labs'}
        autoComplete="organization"
        minLength={2}
        maxLength={100}
        required
        className={INPUT}
      />
      {create.error && (
        <div className="mt-3">
          <Problem>{create.error.message}</Problem>
        </div>
      )}
      <button
        type="submit"
        disabled={create.isPending}
        className={`mt-3 w-full ${buttonLook(look)}`}
      >
        {create.isPending ? 'Please wait…' : 'Create'}
      </button>
    </form>
  )
}
