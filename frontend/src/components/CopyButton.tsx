import { useState } from 'react'

import { Icon } from './Icon'

/** Copies a text, and says so for a moment. */
export function CopyButton({
  text,
  label,
  what,
  isIcon = false,
}: {
  text: string
  label: string
  what?: string
  isIcon?: boolean
}) {
  const [state, setState] = useState<'idle' | 'copied' | 'failed'>('idle')

  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setState('copied')
    } catch {
      setState('failed') // the browser may forbid it; the text can still be selected by hand
    }
    window.setTimeout(() => setState('idle'), 2000)
  }

  const message = state === 'copied' ? 'Copied' : state === 'failed' ? 'Could not copy' : ''
  if (isIcon) {
    return (
      <button
        type="button"
        aria-label={what ? `${label} ${what}` : label}
        title={label}
        onClick={() => void copy()}
        className="flex h-9.5 min-w-9.5 shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-lg px-2 text-[0.81rem] font-semibold tracking-normal text-brand hover:bg-brand-tint focus-visible:outline-2 focus-visible:outline-brand"
      >
        <Icon name={state === 'copied' ? 'check' : 'copy'} />
        <span aria-live="polite" className="empty:hidden">
          {message}
        </span>
      </button>
    )
  }

  return (
    <button
      type="button"
      aria-label={what ? `${label} ${what}` : undefined}
      className="shrink-0 text-sm text-blue-700 hover:underline"
      onClick={() => void copy()}
    >
      <span aria-live="polite">
        {message || label}
      </span>
    </button>
  )
}
