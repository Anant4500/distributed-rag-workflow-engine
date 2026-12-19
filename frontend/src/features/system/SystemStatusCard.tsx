import { useReadiness } from './useReadiness'

const DEPENDENCY_LABELS: Record<string, string> = {
  postgres: 'PostgreSQL + pgvector',
  redis: 'Redis',
  storage: 'Object storage',
}

/** Shows whether the API and each of its dependencies are reachable. */
export function SystemStatusCard() {
  const { data, error, isPending, isFetching, refetch, dataUpdatedAt } = useReadiness()

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
      <header className="mb-4 flex items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">System status</h2>
          <p className="text-sm text-slate-500">Live result of GET /ready, refreshed every 10 s.</p>
        </div>
        <button
          type="button"
          onClick={() => void refetch()}
          disabled={isFetching}
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
        >
          {isFetching ? 'Checking…' : 'Check now'}
        </button>
      </header>

      {isPending && <LoadingRows />}

      {error && !data && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          <p className="font-medium">Can't reach the API.</p>
          <p className="mt-1">{error.message} Is the backend running (docker compose up)?</p>
        </div>
      )}

      {data && (
        <>
          <OverallBadge ready={data.status === 'ready'} />
          <ul className="mt-4 divide-y divide-slate-100">
            {data.checks.map((check) => (
              <li key={check.name} className="flex items-center justify-between py-3 text-sm">
                <span className="flex items-center gap-2">
                  <StatusDot ok={check.ok} />
                  <span className="font-medium text-slate-800">
                    {DEPENDENCY_LABELS[check.name] ?? check.name}
                  </span>
                </span>
                <span className="text-slate-500">
                  {check.ok ? `${Math.round(check.latency_ms)} ms` : check.error}
                </span>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-slate-400">
            Last checked {new Date(dataUpdatedAt).toLocaleTimeString()}
          </p>
        </>
      )}
    </section>
  )
}

function OverallBadge({ ready }: { ready: boolean }) {
  return ready ? (
    <span className="inline-flex rounded-full bg-emerald-100 px-3 py-1 text-sm font-medium text-emerald-800">
      All systems ready
    </span>
  ) : (
    <span className="inline-flex rounded-full bg-amber-100 px-3 py-1 text-sm font-medium text-amber-800">
      Degraded: some dependencies are unavailable
    </span>
  )
}

function StatusDot({ ok }: { ok: boolean }) {
  return (
    <span
      aria-label={ok ? 'available' : 'unavailable'}
      className={`h-2.5 w-2.5 rounded-full ${ok ? 'bg-emerald-500' : 'bg-red-500'}`}
    />
  )
}

function LoadingRows() {
  return (
    <div aria-busy="true" className="space-y-3">
      {[0, 1, 2].map((row) => (
        <div key={row} className="h-5 animate-pulse rounded bg-slate-100" />
      ))}
    </div>
  )
}
