import { useEffect, useState } from 'react'

import { buttonLook } from '../components/buttonLook'
import { Icon } from '../components/Icon'
import { ActionButton } from '../features/frame/actions'
import { Page } from '../features/frame/Page'
import { type ReadinessReport, useReadiness } from '../features/system/useReadiness'

const PARTS: Record<string, { name: string; purpose: string }> = {
  postgres: {
    name: 'Database',
    purpose: 'Keeps people, documents, passages and chats. PostgreSQL with pgvector.',
  },
  redis: {
    name: 'Redis',
    purpose: 'Counts the limits, keeps saved answers and the queue of jobs.',
  },
  storage: { name: 'File storage', purpose: 'Keeps the files that you upload. MinIO.' },
}

/** Whether the server and everything it needs can be reached. Nobody has to sign in for it. */
export function StatusPage() {
  const { data, error, isFetching, refetch, dataUpdatedAt, errorUpdatedAt } = useReadiness()
  // An old report says nothing any more once the server does not answer.
  const report = error ? undefined : data
  return (
    <Page
      title="Status"
      actions={
        <span className="contents max-lg:hidden">
          <ActionButton
            icon="again"
            label="Check now"
            disabled={isFetching}
            onClick={() => void refetch()}
          />
        </span>
      }
    >
      <div className="max-w-205 lg:pt-3">
        <Banner
          state={error ? 'away' : !report ? 'unknown' : report.status === 'ready' ? 'good' : 'bad'}
          reason={error?.message}
          checkedAt={error ? errorUpdatedAt : dataUpdatedAt}
        />
        {report && <Parts report={report} />}
        <button
          type="button"
          disabled={isFetching}
          onClick={() => void refetch()}
          className={`mt-4 w-full lg:hidden ${buttonLook('light')}`}
        >
          Check now
        </button>
      </div>
    </Page>
  )
}

const BANNERS = {
  unknown: { title: 'Checking…', icon: 'clock', look: 'bg-brand', text: '' },
  good: {
    title: 'Everything works',
    icon: 'check',
    look: 'bg-brand',
    text: 'The page checks again every 10 seconds.',
  },
  bad: {
    title: 'Something is not working',
    icon: 'warning',
    look: 'bg-danger-deep',
    text: 'Some parts of the app may fail.',
  },
  away: { title: 'The server cannot be reached', icon: 'warning', look: 'bg-danger-deep', text: '' },
} as const

function Banner({
  state,
  reason = '',
  checkedAt,
}: {
  state: keyof typeof BANNERS
  reason?: string
  checkedAt: number
}) {
  const { title, icon, look, text } = BANNERS[state]
  return (
    <div
      data-color={state === 'good' ? 'green' : 'slate'}
      className={`flex items-center gap-4 rounded-3xl px-5 py-5 text-white lg:gap-5 lg:px-7.5 lg:py-7 ${look}`}
    >
      <span className="grid size-12 shrink-0 place-items-center rounded-2xl bg-white/18 lg:size-14.5 lg:rounded-[1.125rem]">
        <Icon name={icon} className="size-7 lg:size-8" />
      </span>
      <div>
        {/* Only this is read out when it changes, and not every second. */}
        <div role="status">
          <h2 className="font-display text-[1.375rem] leading-[1.15] font-bold tracking-[-0.012em] lg:text-[1.75rem]">
            {title}
          </h2>
        </div>
        <p className="mt-0.75 text-[0.88rem] text-pretty text-white/95 lg:text-[0.94rem]">
          {state === 'good' ? (
            <>
              <CheckedAt time={checkedAt} /> {text}
            </>
          ) : (
            <>
              {reason} {text} {state !== 'unknown' && <CheckedAt time={checkedAt} />}
            </>
          )}
        </p>
      </div>
    </div>
  )
}

/** "Checked 4 seconds ago.", which counts by itself. */
function CheckedAt({ time }: { time: number }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1_000)
    return () => clearInterval(timer)
  }, [])
  const seconds = Math.floor((now - time) / 1000)
  if (seconds < 1) return 'Checked just now.'
  return `Checked ${seconds} ${seconds === 1 ? 'second' : 'seconds'} ago.`
}

function Parts({ report }: { report: ReadinessReport }) {
  return (
    <ul className="mt-2.5">
      {report.checks.map(({ name, ok, latency_ms, error }) => {
        const part = PARTS[name] ?? { name, purpose: '' }
        return (
          <li
            key={name}
            className="grid min-h-20.5 grid-cols-[1.875rem_minmax(0,1fr)_auto] items-center gap-3.5 border-b border-ink/10 py-3.25 last:border-0"
          >
            <Icon
              name={ok ? 'check' : 'close'}
              className={`size-6 stroke-[2.2] ${ok ? 'text-[#1d6b48]' : 'text-danger'}`}
            />
            <div className="min-w-0">
              <h3 className="text-[1.06rem] leading-snug font-bold">{part.name}</h3>
              <p className="text-[0.9rem] leading-[1.45] text-pretty text-quiet">{part.purpose}</p>
            </div>
            {/* The kind of the error is only for developers. */}
            <strong
              title={error ?? undefined}
              className={`text-[0.94rem] font-semibold ${ok ? '' : 'text-danger'}`}
            >
              {ok ? `${Math.round(latency_ms)} ms` : 'No answer'}
            </strong>
          </li>
        )
      })}
    </ul>
  )
}
