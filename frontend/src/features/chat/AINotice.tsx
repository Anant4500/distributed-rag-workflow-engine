import { useState } from 'react'

import { Icon } from '../../components/Icon'
import { providerInfo } from './providers'
import type { AIInfo } from './queries'

const BOX = 'flex gap-3 rounded-[0.875rem] px-4.5 py-3.5 text-sm text-pretty'

/** Where texts are sent. `subject` says what this page sends, such as "Questions and answers". */
export function AINotice({
  info,
  subject,
  usesBackup,
  testMode,
}: {
  info: AIInfo
  subject: string
  usesBackup: boolean
  testMode: string
}) {
  const [isOpen, setIsOpen] = useState(false)
  const ids = usesBackup ? [info.provider, info.second_provider] : [info.provider]
  const providers = ids.flatMap((id) => (id ? [providerInfo(id)] : []))
  const names = providers.map((provider) => provider.name).join(' and ')
  if (!info.is_external || !info.is_free_tier) {
    return (
      <p role="note" className={`${BOX} bg-brand-tint`}>
        <Icon name="shield" className="mt-px size-5 shrink-0 text-brand" />
        <span>
          {info.is_external ? (
            `What you enter, and passages from allowed documents, are sent to ${names}.`
          ) : (
            <>
              <strong>Test mode.</strong> No AI model is connected, and nothing leaves this server.{' '}
              {testMode}
            </>
          )}
        </span>
      </p>
    )
  }
  return (
    <div role="note" className={`${BOX} bg-notice text-notice-ink`}>
      <Icon name="warning" className="mt-px size-5 shrink-0" />
      <div>
        <strong>Do not enter confidential or personal information.</strong> {subject} here use the
        free tier of {names}.{' '}
        <button
          type="button"
          aria-expanded={isOpen}
          onClick={() => setIsOpen(!isOpen)}
          className="cursor-pointer rounded-sm whitespace-nowrap underline hover:no-underline focus-visible:outline-2 focus-visible:outline-notice-ink"
        >
          {providers.length > 1 ? 'What they do with it' : `What ${names} does with it`}
        </button>
        {isOpen && (
          <>
            {providers.length > 1 && (
              <p className="mt-2">Each question can go to one of them, or to both.</p>
            )}
            {providers.map((provider) => (
              <p key={provider.name} className="mt-2">
                {provider.freeTier}
              </p>
            ))}
          </>
        )}
      </div>
    </div>
  )
}
