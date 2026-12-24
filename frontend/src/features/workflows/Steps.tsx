import { Icon, type IconName } from '../../components/Icon'
import { stepFacts, stepTitle } from './labels'
import { isUnfinished, type RunDetail, type Step } from './queries'

const MARKS: Record<
  Step['status'],
  { label: string; icon: IconName | null; circle: string; text: string }
> = {
  succeeded: { label: 'Done', icon: 'check', circle: 'bg-brand text-white', text: '' },
  running: {
    label: 'Running',
    icon: 'spin',
    circle: 'bg-white text-brand inset-ring-2 inset-ring-brand',
    text: 'font-bold',
  },
  queued: {
    label: 'Waiting',
    icon: null,
    circle: 'inset-ring-2 inset-ring-brand/30',
    text: 'text-quiet',
  },
  failed: { label: 'Failed', icon: 'close', circle: 'bg-danger text-white', text: 'text-danger' },
}

/** What the workflow did, and what is still to come. */
export function Steps({ run }: { run: RunDetail }) {
  if (!run.steps.length) {
    return (
      <p className="text-sm text-quiet">
        {isUnfinished(run) ? 'It is waiting for its turn.' : 'It ended before the first step.'}
      </p>
    )
  }
  return (
    <ol className="text-[0.86rem] leading-[1.38]">
      {run.steps.map((step) => {
        const { label, icon, circle, text } = MARKS[step.status]
        const facts = stepFacts(step)
        return (
          <li
            key={step.position}
            className="relative grid grid-cols-[1.375rem_minmax(0,1fr)] gap-3 pb-1.75 not-last:before:absolute not-last:before:top-5.5 not-last:before:bottom-0 not-last:before:left-2.5 not-last:before:w-0.5 not-last:before:bg-brand/25"
          >
            <span className={`grid size-5.5 place-items-center rounded-full ${circle}`}>
              {icon && (
                <Icon
                  name={icon}
                  className={`size-3.5 stroke-[2.6] ${icon === 'spin' ? 'motion-safe:animate-spin' : ''}`}
                />
              )}
              <span className="sr-only">{label}: </span>
            </span>
            <span className={`min-w-0 pt-0.5 wrap-anywhere ${text}`}>
              {stepTitle(step, run.type)}
              {facts && <span className="block text-[0.8rem] font-normal text-quiet">{facts}</span>}
            </span>
          </li>
        )
      })}
    </ol>
  )
}
