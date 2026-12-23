import { useState } from 'react'

/** Copies a text, and says so for a moment. */
export function CopyButton({ text, label, what }: { text: string; label: string; what?: string }) {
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

  return (
    <button
      type="button"
      aria-label={what ? `${label} ${what}` : undefined}
      className="shrink-0 text-sm text-blue-700 hover:underline"
      onClick={() => void copy()}
    >
      <span aria-live="polite">
        {state === 'copied' ? 'Copied' : state === 'failed' ? 'Could not copy' : label}
      </span>
    </button>
  )
}
