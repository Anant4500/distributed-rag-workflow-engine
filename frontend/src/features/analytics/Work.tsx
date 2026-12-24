import { modelName } from '../chat/providers'
import { Facts, Fine, Reasons } from './Answers'
import { count, counted, dollars, duration, NOT_KNOWN } from './format'
import type { Analytics } from './queries'

const HEADING = 'mb-3.5 font-display text-[1.19rem] leading-tight font-bold'

/** All requests to AI models. */
export function Models({ data }: { data: Analytics }) {
  const { models } = data
  const { questions, answered } = data.real_ai.backup
  const withoutTokens = models.reduce((sum, model) => sum + model.requests_without_tokens, 0)
  const hasCosts = models.some((model) => model.estimated_cost_usd !== null)
  const isCostMissing = models.some((model) => model.answers_without_cost > 0)
  const tokens = (value: number | null) => (value === null ? NOT_KNOWN : count(value))
  return (
    <section>
      <h2 className={HEADING}>AI models</h2>
      {models.length === 0 ? (
        <p className="text-sm text-quiet">No AI model was asked in this period.</p>
      ) : (
        <>
          <div className="space-y-4.5">
            {models.map((model) => (
              <div key={`${model.provider} ${model.model}`}>
                <h3 className="mb-1.5 text-[0.97rem] font-bold wrap-anywhere">
                  {modelName(model.model)}
                </h3>
                <Facts
                  facts={[
                    ['Requests', count(model.requests)],
                    ['Failed', count(model.failed)],
                    ['Tokens sent', tokens(model.prompt_tokens)],
                    ['Tokens received', tokens(model.completion_tokens)],
                    ...(hasCosts
                      ? ([['Estimated cost', dollars(model.estimated_cost_usd)]] as [string, string][])
                      : []),
                  ]}
                />
              </div>
            ))}
          </div>
          <Fine>
            {questions === 0
              ? 'The backup model was not needed. '
              : `The backup model took over for ${counted(questions, 'question')} and answered ${count(answered)}. `}
            {withoutTokens > 0 &&
              `${counted(withoutTokens, 'request')} reported no tokens, so the real numbers may be higher. `}
            {isCostMissing &&
              (hasCosts
                ? 'Costs are missing where no price was set or no tokens were reported. '
                : withoutTokens > 0
                  ? 'No costs are shown, because no prices are set or no tokens were reported. '
                  : 'No prices are set, so no costs are shown. ')}
            The workflows are counted as well, and one question can need several requests.
          </Fine>
        </>
      )}
    </section>
  )
}

/** Making documents ready for the search. */
export function Processing({ data }: { data: Analytics }) {
  const { succeeded, failed, unfinished, failures, median_seconds, p95_seconds } = data.processing
  const time = (seconds: number | null) => duration(seconds === null ? null : seconds * 1000)
  return (
    <section>
      <h2 className={HEADING}>Document processing</h2>
      {succeeded + failed + unfinished === 0 ? (
        <p className="text-sm text-quiet">No documents were processed in this period.</p>
      ) : (
        <>
          <Facts
            facts={[
              ['Successful', count(succeeded)],
              ['Failed', count(failed)],
              ...(unfinished
                ? ([['Waiting or running', count(unfinished)]] as [string, string][])
                : []),
              ...(succeeded
                ? ([
                    ['Typical time', time(median_seconds)],
                    ['95% took at most', time(p95_seconds)],
                  ] as [string, string][])
                : []),
            ]}
          />
          <Reasons title="Why it failed" reasons={failures} />
          <Fine>Every try counts, and the time includes waiting. Deleted documents are left out.</Fine>
        </>
      )}
    </section>
  )
}
