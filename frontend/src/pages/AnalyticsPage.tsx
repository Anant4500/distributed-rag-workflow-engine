import { useState } from 'react'
import { useParams } from 'react-router'

import { Columns, SidePanel } from '../components/Columns'
import { Problem } from '../components/fields'
import { Loading } from '../components/Loading'
import { Segments } from '../components/Segments'
import { useIsWide } from '../components/useIsWide'
import { KeyFigures, Reasons, ReusedAnswers, Speed } from '../features/analytics/Answers'
import { count, shortDay } from '../features/analytics/format'
import { OutcomesChart } from '../features/analytics/OutcomesChart'
import {
  type Analytics,
  type Period,
  PERIODS,
  useAnalytics,
} from '../features/analytics/queries'
import { Models, Processing } from '../features/analytics/Work'
import { Page } from '../features/frame/Page'

type Mode = 'real_ai' | 'test_mode'

export function AnalyticsPage() {
  const { organizationId = '' } = useParams()
  // `key` resets the choices, and makes sure that no numbers of another organization stay visible.
  return <Dashboard key={organizationId} organizationId={organizationId} />
}

/** Only for owners and admins. The server refuses everyone else, whose message is shown here. */
function Dashboard({ organizationId }: { organizationId: string }) {
  const isWide = useIsWide()
  const [period, setPeriod] = useState<Period>('30')
  const [chosenMode, setMode] = useState<Mode>()
  const { data, error, isPlaceholderData } = useAnalytics(organizationId, period)

  const periods = (className: string) => (
    <Segments<Period>
      label="Period"
      options={PERIODS.map((days) => ({ value: days, text: `${days} days` }))}
      value={period}
      onChange={setPeriod}
      className={className}
    />
  )
  if (!data) {
    return (
      <Page title="Analytics">
        {error ? (
          <Problem>{error.message}</Problem>
        ) : (
          <Loading />
        )}
      </Page>
    )
  }

  // Start with the real AI, unless there are only questions in test mode.
  const onlyTests = data.real_ai.questions === 0 && data.test_mode.questions > 0
  const mode = chosenMode ?? (onlyTests ? 'test_mode' : 'real_ai')
  const old = isPlaceholderData ? 'opacity-50' : ''
  return (
    <Page title="Analytics" actions={periods('max-lg:hidden')}>
      <Columns
        side={
          isWide ? (
            <SidePanel label="Models and documents">
              <div className={old}>
                <Models data={data} />
                <div className="mt-5 border-t border-brand/20 pt-5">
                  <Processing data={data} />
                </div>
              </div>
            </SidePanel>
          ) : (
            <div className={`mt-8 grid items-start gap-4 md:grid-cols-2 ${old}`}>
              {[<Processing key="documents" data={data} />, <Models key="models" data={data} />].map(
                (part) => (
                  <div key={part.key} data-panel className="rounded-[1.125rem] bg-brand-tint p-5">
                    {part}
                  </div>
                ),
              )}
            </div>
          )
        }
      >
        {periods('mb-3 lg:hidden')}
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
          <p className="text-[0.9rem] text-quiet max-md:order-last max-md:w-full">
            {shortDay(data.first_day)} to {shortDay(data.last_day)}
          </p>
          <Segments<Mode>
            label="Answers from"
            options={[
              { value: 'real_ai', text: `Real AI, ${count(data.real_ai.questions)}` },
              { value: 'test_mode', text: `Test mode, ${count(data.test_mode.questions)}` },
            ]}
            value={mode}
            onChange={setMode}
            className="max-md:w-full"
          />
        </div>
        <div aria-busy={isPlaceholderData} className={old}>
          <Questions data={data} mode={mode} />
        </div>
      </Columns>
    </Page>
  )
}

function Questions({ data, mode }: { data: Analytics; mode: Mode }) {
  const stats = data[mode]
  if (stats.questions === 0) {
    return (
      <p className="py-10 text-center text-quiet">
        {mode === 'real_ai'
          ? 'No questions were asked with real AI in this period.'
          : 'No questions were asked in test mode in this period.'}
      </p>
    )
  }
  return (
    <>
      {mode === 'test_mode' && (
        <p className="mb-5 text-sm text-pretty text-quiet">
          Test mode shows passages from your documents without asking an AI model, so it is much
          faster than real answers.
        </p>
      )}
      <KeyFigures stats={stats} />
      <div className="mt-6.5">
        <OutcomesChart
          days={data.days.map((day) => ({ day: day.day, ...day[mode] }))}
          totals={stats.outcomes}
        />
        <Reasons title="Why questions failed" reasons={stats.failures} />
      </div>
      <div className="mt-8 grid grid-cols-1 gap-x-11 gap-y-7.5 md:grid-cols-2">
        <Speed stats={stats} />
        <ReusedAnswers stats={stats} />
      </div>
    </>
  )
}
