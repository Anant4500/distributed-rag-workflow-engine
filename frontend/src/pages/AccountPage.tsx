import { useMutation } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link } from 'react-router'

import { buttonLook } from '../components/buttonLook'
import { Columns, SidePanel } from '../components/Columns'
import { Field, NewPassword, PasswordField, Problem } from '../components/fields'
import { initial } from '../components/initial'
import { useIsWide } from '../components/useIsWide'
import { useAuth } from '../features/auth/AuthContext'
import { ConfirmNotice } from '../features/auth/ConfirmNotice'
import { Page } from '../features/frame/Page'
import { PART, ROLES } from '../features/organizations/headings'
import { useOrganizations } from '../features/organizations/queries'

export function AccountPage() {
  const isWide = useIsWide()
  return (
    <Page title="Your account">
      <Columns
        side={
          isWide && (
            <SidePanel label="About you">
              <Profile />
              <YourOrganizations />
            </SidePanel>
          )
        }
      >
        {!isWide && (
          <div className="mb-5.5 border-b border-ink/10 pb-5.5">
            <Profile />
          </div>
        )}
        <div className="xl:pt-3">
          <div className="mb-8 max-w-115 empty:hidden">
            <ConfirmNotice />
          </div>
          <Name />
          <hr className="my-8 border-ink/10 lg:my-9" />
          <Password />
        </div>
      </Columns>
    </Page>
  )
}

function Profile() {
  const { user } = useAuth()
  if (!user) return null
  return (
    <div className="flex items-center gap-4">
      <span
        aria-hidden="true"
        className="grid size-16.5 shrink-0 place-items-center rounded-full bg-brand font-display text-[1.7rem] font-bold text-white"
      >
        {initial(user.name ?? user.email)}
      </span>
      <p className="min-w-0 leading-snug wrap-anywhere">
        <strong className="font-display text-[1.375rem] leading-tight">{user.name}</strong>
        <span className="block text-[0.9rem] text-quiet">{user.email}</span>
      </p>
    </div>
  )
}

function YourOrganizations() {
  const { data: organizations } = useOrganizations()
  if (!organizations?.length) return null
  return (
    <section className="mt-6.5 border-t border-brand/20 pt-6">
      <h2 className={`mb-1.5 ${PART}`}>Your organizations</h2>
      <ul>
        {organizations.map(({ id, name, color, my_role }) => (
          <li key={id}>
            <Link
              to={`/organizations/${id}`}
              title={name}
              className="flex min-h-13 items-center gap-3.25 rounded-lg text-[0.92rem] hover:underline focus-visible:outline-2 focus-visible:outline-brand"
            >
              <span
                aria-hidden="true"
                data-color={color}
                className="grid size-9 shrink-0 place-items-center rounded-[0.69rem] bg-brand font-display text-[0.94rem] font-bold text-white"
              >
                {initial(name)}
              </span>
              <strong className="min-w-0 grow truncate font-semibold">{name}</strong>
              <span className="shrink-0 text-[0.86rem] text-quiet">{ROLES[my_role]}</span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  )
}

const HEADING = 'font-display text-[1.375rem] leading-tight font-bold'
const BUTTON = `max-md:w-full ${buttonLook('main')} h-11.5 px-6`

function Success({ children }: { children: ReactNode }) {
  return (
    <p role="status" className="text-[0.9rem] font-semibold text-brand">
      {children}
    </p>
  )
}

function Name() {
  const { user, updateName } = useAuth()
  const save = useMutation({ mutationFn: updateName })
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        save.mutate(String(new FormData(event.currentTarget).get('name')))
      }}
      onChange={() => save.reset()}
      className="max-w-115 space-y-4"
    >
      <div>
        <h2 className={HEADING}>Name</h2>
        <p className="mt-0.75 text-[0.92rem] text-quiet">Others in your organizations see it.</p>
      </div>
      <Field
        label="Your name"
        name="name"
        autoComplete="name"
        defaultValue={user?.name ?? ''}
        maxLength={100}
        required
      />
      {save.error && <Problem>{save.error.message}</Problem>}
      {save.isSuccess && <Success>Your name was saved.</Success>}
      <button type="submit" disabled={save.isPending} className={BUTTON}>
        {save.isPending ? 'Please wait…' : 'Save'}
      </button>
    </form>
  )
}

function Password() {
  const { user, changePassword } = useAuth()
  const change = useMutation({ mutationFn: changePassword })
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        const form = event.currentTarget
        const data = new FormData(form)
        change.mutate(
          {
            current_password: String(data.get('current')),
            new_password: String(data.get('new')),
          },
          { onSuccess: () => form.reset() },
        )
      }}
      onChange={() => change.reset()}
      className="space-y-4"
    >
      <div>
        <h2 className={HEADING}>Password</h2>
        <p className="mt-0.75 text-[0.92rem] text-pretty text-quiet">
          You stay signed in here. All other browsers and devices are signed out within 15 minutes.
        </p>
      </div>
      <div className="max-w-115 space-y-4">
        {/* Password managers save the new password under this address. */}
        <input type="hidden" name="email" autoComplete="username" value={user?.email ?? ''} />
        <PasswordField label="Current password" name="current" autoComplete="current-password" />
        <NewPassword label="New password" name="new" />
        {change.error && <Problem>{change.error.message}</Problem>}
        {change.isSuccess && <Success>Your password was changed.</Success>}
        <button type="submit" disabled={change.isPending} className={BUTTON}>
          {change.isPending ? 'Please wait…' : 'Change password'}
        </button>
      </div>
    </form>
  )
}
