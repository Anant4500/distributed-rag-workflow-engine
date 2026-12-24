import { useState } from 'react'

import { Confirm } from '../../components/Confirm'
import { Icon } from '../../components/Icon'
import { type Document, useDocumentActions } from './queries'
import { STATUS } from './status'

export function DocumentStatus({ document }: { document: Document }) {
  const { label, icon, style } = STATUS[document.status]
  return (
    <span className={`inline-flex items-center gap-1.5 text-[0.84rem] whitespace-nowrap ${style}`}>
      <Icon
        name={icon}
        className={`size-4.25 ${icon === 'spin' ? 'motion-safe:animate-spin' : ''}`}
      />
      {label}
    </span>
  )
}

/** Why processing failed, or that it can be done better now, with a button that does it again. */
export function DocumentNote({
  organizationId,
  document,
}: {
  organizationId: string
  document: Document
}) {
  const { retry } = useDocumentActions(organizationId)
  const [isAsking, setIsAsking] = useState(false)
  const { filename, error, can_manage } = document
  const button =
    'relative cursor-pointer rounded-sm font-semibold whitespace-nowrap text-brand hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand disabled:opacity-60'

  if (error) {
    return (
      <p className="text-[0.84rem] text-pretty text-danger">
        {error}
        {can_manage && (
          <button
            type="button"
            aria-label={`Try ${filename} again`}
            disabled={retry.isPending}
            onClick={() => retry.mutate(document.id)}
            className={`ml-3.5 ${button}`}
          >
            Try again
          </button>
        )}
        {retry.error && (
          <span role="alert" className="block font-semibold">
            {retry.error.message}
          </span>
        )}
      </p>
    )
  }
  return (
    <div className="text-[0.84rem] text-pretty text-quiet">
      The app can divide this document better now.
      <button
        type="button"
        aria-label={`Process ${filename} again`}
        onClick={() => {
          retry.reset()
          setIsAsking(true)
        }}
        className={`ml-3.5 ${button}`}
      >
        Process again
      </button>
      {isAsking && (
        <Confirm
          title={`Process ${filename} again?`}
          action="Process again"
          isBusy={retry.isPending}
          error={retry.error}
          onConfirm={() => retry.mutate(document.id, { onSuccess: () => setIsAsking(false) })}
          onClose={() => setIsAsking(false)}
        >
          <p>
            The app divides its text into passages in a better way now. This can improve new answers.
          </p>
          <p>Until it is ready, it cannot be searched. This usually takes a few seconds.</p>
          <p>
            <strong>
              Older chats and workflow results stay, but they can no longer show the passages that
              they cite from this document. This cannot be undone.
            </strong>
          </p>
        </Confirm>
      )}
    </div>
  )
}
