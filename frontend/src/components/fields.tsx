import { type ComponentProps, type ReactNode, useId, useState } from 'react'

const BOX =
  'flex h-13 items-center rounded-[0.875rem] bg-brand-tint focus-within:outline-2 focus-within:outline-brand has-aria-invalid:outline-2 has-aria-invalid:outline-danger'
const INPUT = 'h-full min-w-0 grow bg-transparent px-4 outline-none placeholder:text-quiet/80'

type Props = ComponentProps<'input'> & {
  label: string
  hint?: string
  /** What is wrong with the value. It is shown in place of the hint. */
  problem?: string | null
}

/** A field with its name above it, in the color of the area around it. */
export function Field({ children, label, hint, problem, ...props }: Props) {
  const id = useId()
  const note = problem ?? hint
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-[0.94rem] font-bold">
        {label}
      </label>
      <div className={BOX}>
        <input
          id={id}
          className={INPUT}
          aria-invalid={problem ? true : undefined}
          aria-describedby={note ? `${id}-note` : undefined}
          {...props}
        />
        {children}
      </div>
      {note && (
        <p
          id={`${id}-note`}
          role={problem ? 'alert' : undefined}
          className={`mt-1.5 text-sm text-pretty ${problem ? 'font-semibold text-danger' : 'text-quiet'}`}
        >
          {note}
        </p>
      )}
    </div>
  )
}

export function PasswordField(props: Omit<Props, 'type'>) {
  const [isShown, setIsShown] = useState(false)
  return (
    <Field maxLength={128} required {...props} type={isShown ? 'text' : 'password'}>
      <button
        type="button"
        aria-label={`${isShown ? 'Hide' : 'Show'} the password`}
        onClick={() => setIsShown(!isShown)}
        className="h-full cursor-pointer rounded-[0.875rem] px-4 text-[0.9rem] font-semibold text-brand hover:underline focus-visible:outline-2 focus-visible:outline-brand"
      >
        {isShown ? 'Hide' : 'Show'}
      </button>
    </Field>
  )
}

/** The same rules wherever somebody chooses a password. The server checks them as well. */
export function NewPassword({ label, name }: { label: string; name: string }) {
  return (
    <PasswordField
      label={label}
      name={name}
      autoComplete="new-password"
      minLength={12}
      hint="At least 12 characters. A few random words work well."
    />
  )
}

const MAIN_BUTTON =
  'flex min-h-13.5 w-full cursor-pointer items-center justify-center rounded-[0.94rem] bg-brand px-6 py-3 font-semibold text-white transition-colors hover:bg-brand-deep focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand disabled:cursor-default disabled:opacity-60'

/** The one thing to do on a page. */
export function MainButton({ type = 'button', ...props }: Omit<ComponentProps<'button'>, 'className'>) {
  return <button type={type} className={MAIN_BUTTON} {...props} />
}

export function Problem({ children }: { children: ReactNode }) {
  return (
    <p
      role="alert"
      className="rounded-[0.875rem] bg-danger-tint px-4 py-3 text-[0.94rem] font-semibold text-pretty text-danger"
    >
      {children}
    </p>
  )
}
