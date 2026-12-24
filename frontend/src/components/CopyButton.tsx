import { useState } from 'react'

import { buttonLook } from './buttonLook'
import { Icon } from './Icon'

type State = 'idle' | 'copied' | 'failed'

const MESSAGES: Record<State, string> = { idle: '', copied: 'Copied', failed: 'Could not copy' }

/** `remembers`: whether it still shows later that this was copied. */
function useCopy(text: string, remembers: boolean) {
  const [state, setState] = useState<State>('idle')
  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setState('copied')
      if (remembers) return
    } catch {
      setState('failed') // the browser may forbid it; the text can still be selected by hand
    }
    window.setTimeout(() => setState('idle'), 2000)
  }
  return { state, copy: () => void copy() }
}

/** Copies a text. `what` says to a screen reader what it is. */
export function CopyIcon({
  text,
  what,
  remembers = false,
}: {
  text: string
  what: string
  /** To keep track of many: those that were copied stay marked. */
  remembers?: boolean
}) {
  const { state, copy } = useCopy(text, remembers)
  const isMarked = remembers && state === 'copied'
  return (
    <button
      type="button"
      aria-label={`Copy ${what}`}
      title="Copy"
      onClick={copy}
      className={`flex h-9.5 min-w-9.5 shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-[0.69rem] px-2 text-[0.81rem] font-semibold tracking-normal focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand ${
        isMarked
          ? 'bg-brand text-white'
          : remembers
            ? 'bg-brand-tint text-brand hover:bg-brand/15 in-data-panel:bg-white in-data-panel:hover:bg-brand/10'
            : 'text-brand hover:bg-brand-tint'
      }`}
    >
      <Icon name={state === 'copied' ? 'check' : 'copy'} />
      <span aria-live="polite" className={remembers && state === 'copied' ? 'sr-only' : 'empty:hidden'}>
        {MESSAGES[state]}
      </span>
    </button>
  )
}

/** The same as an ordinary button with words. */
export function CopyButton({ text, label }: { text: string; label: string }) {
  const { state, copy } = useCopy(text, false)
  return (
    <button type="button" onClick={copy} className={buttonLook('light')}>
      <span aria-live="polite">{MESSAGES[state] || label}</span>
    </button>
  )
}
