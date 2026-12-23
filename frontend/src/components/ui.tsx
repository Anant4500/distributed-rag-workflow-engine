import type { ComponentProps, ReactNode } from 'react'

const FIELD =
  'rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus:outline-2 focus:outline-blue-600'

export function Button({ className = '', type = 'button', ...props }: ComponentProps<'button'>) {
  return (
    <button
      type={type}
      className={`rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700 disabled:opacity-50 ${className}`}
      {...props}
    />
  )
}

export function TextField({
  label,
  hint,
  ...props
}: ComponentProps<'input'> & { label: string; hint?: string }) {
  return (
    <label className="block space-y-1">
      <span className="text-sm font-medium text-slate-700">{label}</span>
      <input className={`w-full ${FIELD}`} {...props} />
      {hint && <span className="block text-xs text-slate-500">{hint}</span>}
    </label>
  )
}

export function TextArea({
  label,
  hint,
  ...props
}: ComponentProps<'textarea'> & { label: string; hint?: string }) {
  return (
    <label className="block space-y-1">
      <span className="text-sm font-medium text-slate-700">{label}</span>
      <textarea className={`block w-full ${FIELD}`} {...props} />
      {hint && <span className="block text-xs text-slate-500">{hint}</span>}
    </label>
  )
}

export function Select(props: ComponentProps<'select'>) {
  return <select className={FIELD} {...props} />
}

export function Card({ children }: { children: ReactNode }) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
      {children}
    </section>
  )
}

export function ErrorNote({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">
      {children}
    </p>
  )
}

export function SuccessNote({ children }: { children: ReactNode }) {
  return (
    <p
      role="status"
      className="rounded-lg border border-green-200 bg-green-50 p-3 text-sm text-green-800"
    >
      {children}
    </p>
  )
}

/** A small button with only a picture. `path` is the drawing of a 24 x 24 icon. */
export function IconButton({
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
