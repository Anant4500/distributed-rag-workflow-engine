import { type KeyboardEvent, type PointerEvent, useState } from 'react'

import { count, shortDay } from './format'
import type { Outcomes } from './queries'

/**
 * From the bottom of a bar to its top. The yellow and the red were chosen by calculation: next to
 * each of the eight colors of organizations, they can be told apart, also with the common kinds of
 * color blindness. Yellow is pale on white, so all numbers are in a table as well.
 */
const PARTS: { key: keyof Outcomes; label: string; color: string }[] = [
  { key: 'answered', label: 'Answered', color: 'bg-brand' },
  { key: 'not_found', label: 'Nothing found', color: 'bg-[#d99a1c]' },
  { key: 'failed', label: 'Failed', color: 'bg-[#eb5f5f]' },
]

export type OutcomesOfDay = Outcomes & { day: string }

const total = (outcomes: Outcomes) => outcomes.answered + outcomes.not_found + outcomes.failed

/** At most four steps of 1, 2, 5, 10, 20, 50, … up to a line that is not below the highest bar. */
function axisTicks(highest: number): number[] {
  let step = 1
  for (let i = 0; highest / step > 4; i++) step = [2, 5, 10][i % 3]! * 10 ** Math.floor(i / 3)
  return Array.from({ length: Math.max(1, Math.ceil(highest / step)) + 1 }, (_, i) => i * step)
}

/** What happened to the questions of each day, as a chart or as a table. */
export function OutcomesChart({ days, totals }: { days: OutcomesOfDay[]; totals: Outcomes }) {
  const [isTable, setIsTable] = useState(false)
  return (
    <section>
      <h2 className="font-display text-[1.19rem] leading-tight font-bold">Questions per day</h2>
      <div className="mt-2 mb-4 flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
        <ul className="flex flex-wrap gap-x-5 gap-y-1">
          {PARTS.map(({ key, label, color }) => (
            <li key={key} className="flex items-center gap-1.75">
              <span aria-hidden="true" className={`size-3 rounded-sm ${color}`} />
              <span>
                {label} <strong>{count(totals[key])}</strong>
              </span>
            </li>
          ))}
        </ul>
        <button
          type="button"
          onClick={() => setIsTable(!isTable)}
          className="cursor-pointer rounded-sm font-semibold text-brand hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand md:ml-auto"
        >
          {isTable ? 'Show as a chart' : 'Show as a table'}
        </button>
      </div>
      {isTable ? <Table days={days} /> : <Bars days={days} />}
    </section>
  )
}

function Bars({ days }: { days: OutcomesOfDay[] }) {
  const [active, setActive] = useState<number | null>(null)
  const ticks = axisTicks(Math.max(...days.map(total)))
  const top = ticks.at(-1)!
  const last = days.length - 1
  const labelEvery = days.length <= 7 ? 1 : days.length <= 31 ? 7 : 18
  const activeDay = active === null ? undefined : days[active]
  const center = ((active ?? 0) + 0.5) / days.length

  /** The nearest day, so nobody has to hit a bar that is only a few pixels wide. */
  function pointAt(event: PointerEvent<HTMLDivElement>) {
    const { left, width } = event.currentTarget.getBoundingClientRect()
    const index = Math.floor(((event.clientX - left) / width) * days.length)
    setActive(Math.min(Math.max(index, 0), last))
  }

  function moveWithKeys(event: KeyboardEvent) {
    const current = active ?? last
    const next = { ArrowLeft: current - 1, ArrowRight: current + 1, Home: 0, End: last }[event.key]
    if (next === undefined) return
    event.preventDefault() // otherwise Home and End scroll the page
    setActive(Math.min(Math.max(next, 0), last))
  }

  return (
    <div className="box-content flex h-48.5 pb-7 text-[0.78rem] text-quiet">
      <div aria-hidden="true" className="relative mr-2 w-5 shrink-0 tabular-nums">
        {ticks.map((tick) => (
          <span
            key={tick}
            className="absolute right-0 translate-y-1/2"
            style={{ bottom: `${(tick / top) * 100}%` }}
          >
            {count(tick)}
          </span>
        ))}
      </div>
      <div
        role="group"
        aria-label="Questions per day. Use the arrow keys to go through the days."
        tabIndex={0}
        className="relative flex min-w-0 grow rounded-sm focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-brand"
        onPointerMove={pointAt}
        onPointerDown={pointAt}
        // A finger "leaves" as soon as it is lifted. Then the numbers should stay.
        onPointerLeave={(event) => event.pointerType === 'mouse' && setActive(null)}
        onKeyDown={moveWithKeys}
        onFocus={() => setActive((current) => current ?? last)}
        onBlur={() => setActive(null)}
      >
        {ticks.map((tick) => (
          <span
            key={tick}
            aria-hidden="true"
            className={`absolute inset-x-0 border-t ${tick === 0 ? 'border-ink/30' : 'border-ink/8'}`}
            style={{ bottom: `${(tick / top) * 100}%` }}
          />
        ))}
        {days.map((day, index) => (
          <div
            key={day.day}
            aria-hidden="true"
            className={`relative flex min-w-0 flex-1 items-end justify-center ${index === active ? 'bg-brand/8' : ''}`}
          >
            {/* A gap of 2 pixels, or less if 90 days have to fit on a phone. */}
            <div
              className="flex w-[max(68%,calc(100%-2px))] max-w-4 flex-col-reverse gap-0.5 overflow-hidden rounded-t"
              style={{ height: `${(total(day) / top) * 100}%` }}
            >
              {PARTS.filter(({ key }) => day[key] > 0).map(({ key, color }) => (
                // At least 2 pixels, so that one failure among many answers can still be seen.
                <div
                  key={key}
                  className={`min-h-0.5 basis-0 transition-colors ${color}`}
                  style={{ flexGrow: day[key] }}
                />
              ))}
            </div>
            {index % labelEvery === 0 && (
              <span className="absolute top-full mt-1.5 whitespace-nowrap">{shortDay(day.day)}</span>
            )}
          </div>
        ))}
        {activeDay && (
          <div
            aria-live="polite"
            className="pointer-events-none absolute top-0 z-10 rounded-[0.69rem] bg-ink px-3.25 py-2.25 text-[0.81rem] leading-normal whitespace-nowrap text-white"
            // Beside the day, on the side with more room, so that the bar stays visible.
            style={
              center < 0.5
                ? { left: `calc(${center * 100}% + 1rem)` }
                : { right: `calc(${(1 - center) * 100}% + 1rem)` }
            }
          >
            <p className="font-bold">{shortDay(activeDay.day)}</p>
            {total(activeDay) === 0 && <p>No questions</p>}
            {PARTS.filter(({ key }) => activeDay[key] > 0).map(({ key, label }) => (
              <p key={key}>
                {count(activeDay[key])} {label.toLowerCase()}
              </p>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

function Table({ days }: { days: OutcomesOfDay[] }) {
  return (
    <div
      role="region"
      aria-label="Questions per day"
      tabIndex={0}
      className="relative max-h-72 overflow-auto quiet-scrollbar focus-visible:outline-2 focus-visible:outline-brand"
    >
      <table className="w-full text-left text-[0.9rem] tabular-nums">
        <caption className="pb-2 text-left text-[0.81rem] text-quiet">
          Days without questions are left out.
        </caption>
        <thead className="text-[0.84rem] text-quiet">
          <tr className="border-b border-ink/15">
            <th className="py-2 pr-4 font-normal">Day</th>
            {PARTS.map(({ key, label }) => (
              <th key={key} className="py-2 pr-4 text-right font-normal">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-ink/8">
          {days
            .filter((day) => total(day) > 0)
            .reverse()
            .map((day) => (
              <tr key={day.day}>
                <th className="py-2 pr-4 font-normal whitespace-nowrap">{shortDay(day.day)}</th>
                {PARTS.map(({ key }) => (
                  <td key={key} className="py-2 pr-4 text-right">
                    {count(day[key])}
                  </td>
                ))}
              </tr>
            ))}
        </tbody>
      </table>
    </div>
  )
}
