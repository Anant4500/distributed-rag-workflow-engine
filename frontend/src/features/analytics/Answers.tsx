import type { ReactNode } from 'react'

import { count, counted, duration, reasonText, share } from './format'
import type { QuestionStats, Reason } from './queries'

const HEADING = 'font-display text-[1.19rem] leading-tight font-bold'
const SMALL = 'text-[0.83rem] leading-normal text-pretty text-quiet'

/** The four most important numbers. */
export function KeyFigures({ stats }: { stats: QuestionStats }) {
  const { questions, outcomes, new_answers, reuse } = stats
  const reused = reuse.exact + reuse.semantic
  const figures = [
    [count(questions), questions === 1 ? 'question' : 'questions'],
    [share(outcomes.answered, questions), 'answered'],
    [new_answers.count ? duration(new_answers.median_ms) : '–', 'typical answer time'],
    [reused ? share(reused, reuse.looked_up) : '0', 'reused answers'],
  ]
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-4 md:flex md:justify-between">
      {figures.map(([value, name]) => (
        <div key={name} className="flex flex-col-reverse justify-end">
          <dt className="text-sm text-quiet">{name}</dt>
          <dd className="font-display text-[2.25rem] leading-[1.05] font-bold tracking-[-0.02em] text-brand lg:text-[2.5rem]">
            {value}
          </dd>
        </div>
      ))}
    </dl>
  )
}

export function Speed({ stats: { new_answers, reused_answers } }: { stats: QuestionStats }) {
  const rows: [string, number | null][] = []
  if (new_answers.count) {
    rows.push(['New answer', new_answers.median_ms], ['Slowest cases', new_answers.p95_ms])
  }
  if (reused_answers.count) rows.push(['Reused answer', reused_answers.median_ms])
  const slowest = Math.max(1, ...rows.map(([, value]) => value ?? 0))
  return (
    <section>
      <h2 className={HEADING}>Speed</h2>
      {rows.length === 0 && <p className={`mt-2 ${SMALL}`}>No question was answered in this period.</p>}
      <dl className="mt-3 grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1.5 text-[0.89rem]">
        {rows.map(([name, value]) => (
          <div key={name} className="contents">
            <dt>{name}</dt>
            <dd aria-hidden="true" className="h-3 overflow-hidden rounded-full bg-brand-tint">
              <div
                className="h-full min-w-0.5 rounded-full bg-brand"
                style={{ width: `${((value ?? 0) / slowest) * 100}%` }}
              />
            </dd>
            <dd className="text-right font-bold">{duration(value)}</dd>
          </div>
        ))}
      </dl>
      <p className={`mt-2.5 empty:hidden ${SMALL}`}>
        {new_answers.count > 0 &&
          `95% of the new answers took at most ${duration(new_answers.p95_ms)}. `}
        {rows.length > 0 && 'The time of your internet connection is not included.'}
      </p>
    </section>
  )
}

export function ReusedAnswers({ stats: { reuse } }: { stats: QuestionStats }) {
  const { looked_up, exact, semantic, unavailable } = reuse
  const parts = [
    { name: 'Same question', value: exact, color: 'bg-brand' },
    {
      name: 'Other words, same meaning',
      value: semantic,
      color: 'bg-[color-mix(in_srgb,var(--brand)_55%,white)]',
    },
    { name: 'New answer needed', value: looked_up - exact - semantic, color: 'bg-ink/12' },
  ]
  return (
    <section>
      <h2 className={HEADING}>Reused answers</h2>
      {exact + semantic === 0 ? (
        <p className={`mt-2 ${SMALL}`}>
          None in this period. When a question was answered before, the app can use that answer again
          without asking the AI.
        </p>
      ) : (
        <>
          <div aria-hidden="true" className="mt-3.5 mb-3 flex h-4 gap-0.5">
            {parts
              .filter(({ value }) => value > 0)
              .map(({ name, value, color }) => (
                <div
                  key={name}
                  className={`min-w-0.75 basis-0 rounded-sm ${color}`}
                  style={{ flexGrow: value }}
                />
              ))}
          </div>
          <dl className="space-y-0.75 text-[0.89rem]">
            {parts.map(({ name, value, color }) => (
              <div key={name} className="flex items-center gap-2">
                <span aria-hidden="true" className={`size-3 shrink-0 rounded-sm ${color}`} />
                <dt className="grow">{name}</dt>
                <dd className="font-bold">{count(value)}</dd>
              </div>
            ))}
          </dl>
        </>
      )}
      {unavailable > 0 && (
        <p className={`mt-2.5 ${SMALL}`}>
          For {counted(unavailable, 'question')}, the store of saved answers could not be reached.
        </p>
      )}
    </section>
  )
}

export function Reasons({ title, reasons }: { title: string; reasons: Reason[] }) {
  if (reasons.length === 0) return null
  return (
    <section className="mt-3.5 text-[0.86rem]">
      <h3 className="font-semibold">{title}</h3>
      <ul className="mt-1 space-y-1 text-quiet">
        {reasons.map((reason) => (
          <li key={reason.code} className="flex justify-between gap-4">
            <span>{reasonText(reason.code)}</span>
            <span>{count(reason.count)}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Names and their values, one below the other. */
export function Facts({ facts }: { facts: [string, string][] }) {
  return (
    <dl className="space-y-1.5 text-[0.89rem]">
      {facts.map(([name, value]) => (
        <div key={name} className="flex justify-between gap-4">
          <dt className="text-quiet">{name}</dt>
          <dd className="font-semibold">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

export function Fine({ children }: { children: ReactNode }) {
  return <p className={`mt-3 ${SMALL}`}>{children}</p>
}
