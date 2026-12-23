import { type KeyboardEvent, type PointerEvent, useState } from 'react'

import { count, share, shortDay } from './format'
import type { Outcomes } from './queries'

/**
 * From the bottom of a bar to its top. The colors were checked: they can be told apart with the
 * common kinds of color blindness. Yellow is pale on white, so all numbers are in a table as well.
 */
const PARTS: { key: keyof Outcomes; label: string; color: string }[] = [
  { key: 'answered', label: 'Answered', color: 'bg-[#257de0]' },
  { key: 'not_found', label: 'Nothing found', color: 'bg-[#f2a600]' },
  { key: 'failed', label: 'Failed', color: 'bg-[#dc3c3d]' },
]

export type OutcomesOfDay = Outcomes & { day: string }

const total = (outcomes: Outcomes) => outcomes.answered + outcomes.not_found + outcomes.failed

/** At most four steps of 1, 2, 5, 10, 20, 50, … up to a line that is not below the highest bar. */
function axisTicks(highest: number): number[] {
  let step = 1
  for (let i = 0; highest / step > 4; i++) step = [2, 5, 10][i % 3] * 10 ** Math.floor(i / 3)
  return Array.from({ length: Math.max(1, Math.ceil(highest / step)) + 1 }, (_, i) => i * step)
}

/** What happened to the questions of each day: one stacked bar per day, and the same as a table. */
export function OutcomesChart({ days, totals }: { days: OutcomesOfDay[]; totals: Outcomes }) {
  const [active, setActive] = useState<number | null>(null)
  const ticks = axisTicks(Math.max(...days.map(total)))
  const top = ticks[ticks.length - 1]
  const last = days.length - 1
  const labelEvery = days.length <= 7 ? 1 : Math.ceil(days.length / 5)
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
    <div>
      <ul className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
        {PARTS.map(({ key, label, color }) => (
          <li key={key} className="flex items-center gap-2">
            <span aria-hidden className={`size-3 rounded-sm ${color}`} />
            <span className="text-slate-600">{label}</span>
            <span className="font-medium">{count(totals[key])}</span>
            <span className="text-slate-500">{share(totals[key], total(totals))}</span>
          </li>
        ))}
      </ul>

      <div className="mt-6 flex h-48 text-xs text-slate-500">
        <div aria-hidden className="relative mr-2 w-8 shrink-0 tabular-nums">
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
          className="relative flex min-w-0 grow focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-blue-600"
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
              aria-hidden
              className={`absolute inset-x-0 border-t ${tick === 0 ? 'border-slate-400' : 'border-slate-200'}`}
              style={{ bottom: `${(tick / top) * 100}%` }}
            />
          ))}
          {days.map((day, index) => (
            <div
              key={day.day}
              aria-hidden
              className={`relative flex min-w-0 flex-1 items-end justify-center ${index === active ? 'bg-slate-900/5' : ''}`}
            >
              {/* A gap of 2 pixels, or less if 90 days have to fit on a phone. */}
              <div
                className="flex w-[max(75%,calc(100%-2px))] max-w-6 flex-col-reverse gap-0.5 overflow-hidden rounded-t"
                style={{ height: `${(total(day) / top) * 100}%` }}
              >
                {PARTS.filter(({ key }) => day[key] > 0).map(({ key, color }) => (
                  // At least 2 pixels, so that one failure among many answers can still be seen.
                  <div key={key} className={`min-h-0.5 basis-0 ${color}`} style={{ flexGrow: day[key] }} />
                ))}
              </div>
              {(last - index) % labelEvery === 0 && (
                <span className="absolute top-full mt-2 whitespace-nowrap">{shortDay(day.day)}</span>
              )}
            </div>
          ))}
          {activeDay && (
            <div
              aria-live="polite"
              className="pointer-events-none absolute top-0 z-10 rounded-lg border border-slate-200 bg-white px-3 py-2 whitespace-nowrap shadow-md"
              // Beside the day, on the side with more room, so that the bar stays visible.
              style={
                center < 0.5
                  ? { left: `calc(${center * 100}% + 1rem)` }
                  : { right: `calc(${(1 - center) * 100}% + 1rem)` }
              }
            >
              <p className="mb-1">{shortDay(activeDay.day)}</p>
              {PARTS.map(({ key, label, color }) => (
                <p key={key} className="flex items-center gap-2">
                  <span aria-hidden className={`h-0.5 w-3 ${color}`} />
                  <span className="font-semibold text-slate-900">{count(activeDay[key])}</span>
                  {label}
                </p>
              ))}
            </div>
          )}
        </div>
      </div>

      <details className="mt-10 text-sm">
        <summary className="cursor-pointer text-slate-600 hover:text-slate-900">
          Show as a table
        </summary>
        <div className="mt-3 max-h-72 overflow-auto">
          <table className="w-full text-left tabular-nums">
            <caption className="pb-2 text-left text-xs text-slate-500">
              Days without questions are left out.
            </caption>
            <thead className="text-slate-500">
              <tr className="border-b border-slate-200">
                <th className="py-2 pr-4 font-normal">Day</th>
                {PARTS.map(({ key, label }) => (
                  <th key={key} className="py-2 pr-4 text-right font-normal">
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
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
      </details>
    </div>
  )
}
