import type { ReactNode } from 'react'

import { dayOf } from '../../components/dates'
import { Problem } from '../../components/fields'
import { CitedText } from '../../components/Sources'
import { modelName } from '../chat/providers'
import { formatDuration, runSubject } from './labels'
import { isUnfinished, type RunDetail } from './queries'

/** What a workflow is about, and what it has written. */
export function RunText({
  run,
  corner,
  onShowSource,
}: {
  run: RunDetail
  /** Stands next to the title. */
  corner: ReactNode
  onShowSource: (number: number) => void
}) {
  return (
    <article className="max-w-165">
      <div className="flex items-start gap-3.5">
        <h2 className="min-w-0 grow font-display text-[1.44rem] leading-[1.2] font-bold tracking-[-0.01em] text-balance wrap-anywhere lg:text-[1.69rem]">
          {runSubject(run)}
        </h2>
        {corner}
      </div>
      <p role="status" className="mt-1.5 text-sm text-quiet">
        {progress(run)}
      </p>
      {run.type === 'compare' && (
        // The text names the documents like this, because file names are never sent to a model.
        <ul className="mt-4 space-y-1.5 text-[0.9rem]">
          {run.documents.map((document, index) => (
            <li key={document.id} className="flex items-baseline gap-2.5">
              <span className="shrink-0 rounded-[0.44rem] bg-brand-tint px-2 py-0.5 text-[0.78rem] font-semibold text-brand">
                Document {index + 1}
              </span>
              <span className="min-w-0 wrap-anywhere">{document.filename ?? 'deleted'}</span>
            </li>
          ))}
          {run.topic && (
            <li className="flex items-baseline gap-2.5">
              <span className="shrink-0 rounded-[0.44rem] bg-brand-tint px-2 py-0.5 text-[0.78rem] font-semibold text-brand">
                Topic
              </span>
              <span className="min-w-0 wrap-anywhere">{run.topic}</span>
            </li>
          )}
        </ul>
      )}
      {run.error && (
        <div className="mt-5">
          <Problem>{run.error}</Problem>
        </div>
      )}
      <div className="mt-5 space-y-4.5 text-[0.94rem] leading-[1.6] lg:text-[0.97rem]">
        {run.sections.map(({ heading, text }, index) => (
          <section key={index}>
            {heading && (
              <h3 className="mb-1.5 font-display text-[1.16rem] leading-snug font-bold wrap-anywhere">
                {heading}
              </h3>
            )}
            <CitedText text={text} citations={run.citations} onShow={onShowSource} />
          </section>
        ))}
      </div>
      <Notes run={run} />
    </article>
  )
}

function progress(run: RunDetail): string {
  const goesOn = 'You can leave this page, it keeps working.'
  if (run.status === 'queued') return `Waiting to begin. ${goesOn}`
  if (run.status === 'running') return `Working on it. ${goesOn}`
  const day = dayOf(run.completed_at ?? run.created_at)
  const when = day === 'Today' || day === 'Yesterday' ? day.toLowerCase() : `on ${day}`
  if (run.status === 'failed') return `Failed ${when}`
  if (!run.started_at || !run.completed_at) return `Finished ${when}`
  const duration = new Date(run.completed_at).getTime() - new Date(run.started_at).getTime()
  return `Finished ${when} in ${formatDuration(duration)}`
}

/** What a reader should know, such as parts that were not read, and who wrote the text. */
function Notes({ run }: { run: RunDetail }) {
  if (isUnfinished(run)) return null
  const writer = run.steps.findLast((step) => step.action === 'write')
  const notes = [...run.notes]
  if (run.sections.length && writer?.provider) {
    notes.push(
      writer.provider === 'fake'
        ? 'Written in test mode, so it only quotes some passages.'
        : `Written by ${modelName(writer.model ?? '')}. It can contain mistakes: please compare it with the sources.`,
    )
  }
  if (!notes.length) return null
  return (
    <p
      role="note"
      className="mt-5.5 rounded-[0.875rem] bg-ink/5 px-4.25 py-3.25 text-[0.84rem] leading-normal text-pretty text-quiet"
    >
      {notes.join(' ')}
    </p>
  )
}
