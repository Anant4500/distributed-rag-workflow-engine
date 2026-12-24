import { Problem } from '../../components/fields'
import { PART } from './headings'
import { type MyRequest, useMyRequestActions } from './joining'

/** What became of the requests to join. */
export function RequestList({ requests }: { requests: MyRequest[] }) {
  const { takeBack } = useMyRequestActions()
  if (!requests.length && !takeBack.error) return null
  return (
    <section>
      <h2 className={`mb-1 ${PART}`}>Your requests</h2>
      {takeBack.error && <Problem>{takeBack.error.message}</Problem>}
      <ul aria-label="Your requests">
        {requests.map(({ id, organization_name: name, status }) => (
          <li
            key={id}
            className="flex min-h-13.5 flex-wrap items-center gap-x-3.5 gap-y-1 border-b border-ink/8 py-2 text-[0.92rem] last:border-0"
          >
            <strong className="min-w-0 grow font-semibold wrap-anywhere max-md:basis-full">
              {name}
            </strong>
            {status === 'waiting' ? (
              <>
                <span className="text-quiet">Waiting for approval</span>
                <button
                  type="button"
                  aria-label={`Take back the request for ${name}`}
                  disabled={takeBack.isPending}
                  onClick={() => takeBack.mutate(id)}
                  className="cursor-pointer rounded-sm font-semibold text-brand hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand disabled:opacity-60"
                >
                  Take back
                </button>
              </>
            ) : (
              <strong className="font-semibold text-danger">Rejected</strong>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}

/** For somebody who is in no organization yet, so this is all there is to know. */
export function WaitingCard({ request }: { request: MyRequest }) {
  const { takeBack } = useMyRequestActions()
  const { id, organization_name: name, organization_color: color } = request
  return (
    <section
      data-color={color}
      className="rounded-[1.375rem] bg-brand px-5.5 py-6 text-white md:px-6.5 md:py-7"
    >
      <h2 className="font-display text-[1.5rem] leading-[1.2] font-bold text-balance wrap-anywhere">
        You asked to join {name}
      </h2>
      <p className="mt-2 mb-5 text-[0.94rem] text-pretty wrap-anywhere text-white/95">
        An owner or admin decides. You can leave this page open: {name} appears here as soon as you are accepted.
      </p>
      {takeBack.error && (
        <div className="mb-3">
          <Problem>{takeBack.error.message}</Problem>
        </div>
      )}
      <button
        type="button"
        disabled={takeBack.isPending}
        onClick={() => takeBack.mutate(id)}
        className="h-11.5 w-full cursor-pointer rounded-[0.81rem] bg-brand-deep font-semibold hover:bg-white hover:text-brand focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white disabled:opacity-60"
      >
        Take back the request
      </button>
    </section>
  )
}
