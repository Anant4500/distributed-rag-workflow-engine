import { type ReactNode, useState } from 'react'
import { useParams } from 'react-router'

import { Card, ErrorNote, Select } from '../components/ui'
import {
  count,
  counted,
  dollars,
  duration,
  NOT_KNOWN,
  reasonText,
  share,
  shortDay,
} from '../features/analytics/format'
import { OutcomesChart } from '../features/analytics/OutcomesChart'
import {
  type Analytics,
  type Period,
  PERIODS,
  type QuestionStats,
  type Reason,
  useAnalytics,
} from '../features/analytics/queries'
import { modelName } from '../features/chat/providers'

type Mode = 'real_ai' | 'test_mode'

export function AnalyticsPage() {
  const { organizationId = '' } = useParams()
  // `key` resets the choices, and makes sure that no numbers of another organization stay visible.
  return <Dashboard key={organizationId} organizationId={organizationId} />
}

/** Only for owners and admins. The server refuses everyone else, whose message is shown here. */
function Dashboard({ organizationId }: { organizationId: string }) {
  const [period, setPeriod] = useState<Period>('30')
  const [chosenMode, setMode] = useState<Mode>()
  const { data, error, isPending, isPlaceholderData } = useAnalytics(organizationId, period)

  if (isPending) return <p className="text-sm text-slate-500">Loading…</p>
  if (error) return <ErrorNote>{error.message}</ErrorNote>

  // Start with the real AI, unless there are only questions in test mode.
  const onlyTests = data.real_ai.questions === 0 && data.test_mode.questions > 0
  const mode = chosenMode ?? (onlyTests ? 'test_mode' : 'real_ai')

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <Select
          aria-label="Period"
          value={period}
          onChange={(event) => setPeriod(event.target.value as Period)}
        >
          {PERIODS.map((days) => (
            <option key={days} value={days}>
              Last {days} days
            </option>
          ))}
        </Select>
        <span className="text-slate-500">
          {shortDay(data.first_day)} to {shortDay(data.last_day)}
        </span>
      </div>
      <div
        aria-busy={isPlaceholderData}
        className={`space-y-6 ${isPlaceholderData ? 'opacity-50' : ''}`}
      >
        <Questions data={data} mode={mode} onChange={setMode} />
        <Models data={data} />
        <Processing data={data} />
      </div>
    </div>
  )
}

function Questions({
  data,
  mode,
  onChange,
}: {
  data: Analytics
  mode: Mode
  onChange: (mode: Mode) => void
}) {
  const stats = data[mode]
  return (
    <Card>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">Questions</h2>
        <div role="group" aria-label="Answers from" className="flex rounded-lg bg-slate-100 p-1 text-sm">
          {(['real_ai', 'test_mode'] as const).map((item) => (
            <button
              key={item}
              type="button"
              aria-pressed={item === mode}
              className={`rounded-md px-3 py-1 ${item === mode ? 'bg-white font-medium shadow-sm' : 'text-slate-600 hover:text-slate-900'}`}
              onClick={() => onChange(item)}
            >
              {item === 'real_ai' ? 'Real AI' : 'Test mode'} ({count(data[item].questions)})
            </button>
          ))}
        </div>
      </div>
      {mode === 'test_mode' && (
        <p className="mb-4 text-sm text-slate-600">
          Test mode shows passages from your documents without asking an AI model, so it is much
          faster than real answers.
        </p>
      )}
      {stats.questions === 0 ? (
        <Empty>
          {mode === 'real_ai'
            ? 'No questions were asked with real AI in this period.'
            : 'No questions were asked in test mode in this period.'}
        </Empty>
      ) : (
        <div className="space-y-8">
          <div>
            <OutcomesChart
              days={data.days.map((day) => ({ day: day.day, ...day[mode] }))}
              totals={stats.outcomes}
            />
            <Reasons title="Why questions failed" reasons={stats.failures} />
          </div>
          <Speed stats={stats} />
          <ReusedAnswers stats={stats} />
        </div>
      )}
    </Card>
  )
}

function Speed({ stats }: { stats: QuestionStats }) {
  const { new_answers: fresh, reused_answers: reused } = stats
  return (
    <Section
      title="Speed"
      note="Time inside the app, from the question to the answer. Your internet connection is not included."
    >
      <Stats>
        <Stat
          label="New answer, typical"
          value={fresh.count ? duration(fresh.median_ms) : '–'}
          note={`Middle of ${counted(fresh.count, 'answer')}`}
        />
        <Stat
          label="New answer, slowest cases"
          value={fresh.count ? duration(fresh.p95_ms) : '–'}
          note="95% were at least this fast"
        />
        <Stat
          label="Reused answer, typical"
          value={reused.count ? duration(reused.median_ms) : '–'}
          note={reused.count ? `Middle of ${counted(reused.count, 'answer')}` : 'None in this period'}
        />
      </Stats>
    </Section>
  )
}

function ReusedAnswers({ stats }: { stats: QuestionStats }) {
  const { looked_up: lookedUp, exact, semantic, unavailable } = stats.reuse
  return (
    <Section
      title="Reused answers"
      note="If a question was answered before, the app can use that answer again without asking the AI model."
    >
      <Stats>
        <Stat
          label="Reused"
          value={lookedUp ? share(exact + semantic, lookedUp) : '–'}
          note={
            lookedUp
              ? `${count(exact + semantic)} of ${counted(lookedUp, 'question')} looked up`
              : 'No question was looked up'
          }
        />
        <Stat label="Same question" value={count(exact)} />
        <Stat label="Other words, same meaning" value={count(semantic)} />
      </Stats>
      {unavailable > 0 && (
        <p className="mt-3 text-sm text-slate-600">
          For {counted(unavailable, 'question')}, the store of saved answers could not be reached.
        </p>
      )}
    </Section>
  )
}

function Models({ data }: { data: Analytics }) {
  const { models } = data
  const { questions, answered } = data.real_ai.backup
  const withoutTokens = models.reduce((sum, model) => sum + model.requests_without_tokens, 0)
  return (
    <Card>
      <h2 className="text-lg font-semibold">AI models</h2>
      <p className="mt-1 mb-4 text-sm text-slate-500">
        All requests from the chat and the workflows. One question or workflow can need several.
      </p>
      {models.length === 0 ? (
        <Empty>No AI model was asked in this period.</Empty>
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm tabular-nums">
              <thead className="text-slate-500">
                <tr className="border-b border-slate-200">
                  <th className="py-2 pr-6 font-normal">Model</th>
                  {['Requests', 'Failed', 'Tokens sent', 'Tokens received', 'Estimated cost'].map(
                    (title) => (
                      <th key={title} className="py-2 pl-4 text-right font-normal whitespace-nowrap">
                        {title}
                      </th>
                    ),
                  )}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {models.map((model) => (
                  <tr key={`${model.provider} ${model.model}`}>
                    <th className="py-3 pr-6 font-medium whitespace-nowrap">
                      {modelName(model.model)}
                    </th>
                    {[
                      count(model.requests),
                      count(model.failed),
                      model.prompt_tokens === null ? NOT_KNOWN : count(model.prompt_tokens),
                      model.completion_tokens === null ? NOT_KNOWN : count(model.completion_tokens),
                      dollars(model.estimated_cost_usd),
                    ].map((value, index) => (
                      <td key={index} className="py-3 pl-4 text-right whitespace-nowrap">
                        {value}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-4 space-y-1 text-sm text-slate-600">
            <p>
              {questions === 0
                ? 'The backup model was not needed.'
                : `The backup model took over for ${counted(questions, 'question')} and answered ${count(answered)}.`}
            </p>
            {withoutTokens > 0 && (
              <p>
                {counted(withoutTokens, 'request')} reported no tokens, so the real numbers may be
                higher.
              </p>
            )}
            {models.some((model) => model.answers_without_cost > 0) && (
              <p>Costs are missing where no price was set or no tokens were reported.</p>
            )}
          </div>
        </>
      )}
    </Card>
  )
}

function Processing({ data }: { data: Analytics }) {
  const { succeeded, failed, unfinished, failures, ...seconds } = data.processing
  const inMilliseconds = (value: number | null) => (value === null ? null : value * 1000)
  return (
    <Card>
      <h2 className="text-lg font-semibold">Document processing</h2>
      <p className="mt-1 mb-4 text-sm text-slate-500">
        Every try counts, but deleted documents are not included.
      </p>
      {succeeded + failed + unfinished === 0 ? (
        <Empty>No documents were processed in this period.</Empty>
      ) : (
        <>
          <Stats>
            <Stat
              label="Successful"
              value={count(succeeded)}
              note={unfinished ? `${count(unfinished)} waiting or running` : undefined}
            />
            <Stat label="Failed" value={count(failed)} />
            <Stat
              label="Typical time"
              value={succeeded ? duration(inMilliseconds(seconds.median_seconds)) : '–'}
              note={
                succeeded
                  ? `95% took at most ${duration(inMilliseconds(seconds.p95_seconds))}, with waiting`
                  : undefined
              }
            />
          </Stats>
          <Reasons title="Why documents failed" reasons={failures} />
        </>
      )}
    </Card>
  )
}

function Section({ title, note, children }: { title: string; note: string; children: ReactNode }) {
  return (
    <section className="border-t border-slate-100 pt-6">
      <h3 className="font-medium">{title}</h3>
      <p className="mt-1 mb-4 text-sm text-slate-500">{note}</p>
      {children}
    </section>
  )
}

function Stats({ children }: { children: ReactNode }) {
  return <dl className="grid gap-x-6 gap-y-4 sm:grid-cols-3">{children}</dl>
}

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div>
      <dt className="text-sm text-slate-600">{label}</dt>
      <dd className="mt-1 text-2xl font-semibold">{value}</dd>
      {note && <dd className="mt-1 text-xs text-slate-500">{note}</dd>}
    </div>
  )
}

function Reasons({ title, reasons }: { title: string; reasons: Reason[] }) {
  if (reasons.length === 0) return null
  return (
    <div className="mt-6 text-sm">
      <h3 className="font-medium">{title}</h3>
      <ul className="mt-2 divide-y divide-slate-100">
        {reasons.map((reason) => (
          <li key={reason.code} className="flex justify-between gap-4 py-2">
            <span>{reasonText(reason.code)}</span>
            <span className="tabular-nums">{count(reason.count)}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

function Empty({ children }: { children: ReactNode }) {
  return <p className="py-6 text-center text-sm text-slate-500">{children}</p>
}
