import { type ReactNode, useState } from 'react'
import { useNavigate, useParams } from 'react-router'

import { buttonLook } from '../components/buttonLook'
import { Columns, SidePanel } from '../components/Columns'
import { Confirm } from '../components/Confirm'
import { Problem } from '../components/fields'
import { Icon } from '../components/Icon'
import { Sheet } from '../components/Modal'
import { SourceList } from '../components/Sources'
import { useIsWide } from '../components/useIsWide'
import { useAIInfo } from '../features/chat/queries'
import { ActionButton, ActionLink } from '../features/frame/actions'
import { Page } from '../features/frame/Page'
import { runTitle, WORKFLOWS } from '../features/workflows/labels'
import {
  isUnfinished,
  type RunDetail,
  useDeleteRun,
  useRun,
} from '../features/workflows/queries'
import { RunList } from '../features/workflows/RunList'
import { RunText } from '../features/workflows/RunText'
import { StartForm } from '../features/workflows/StartForm'
import { Steps } from '../features/workflows/Steps'

const PANEL_HEADING = 'font-display text-[1.16rem] leading-tight font-bold'

/** Start a workflow, watch its steps, and read its result. Only you can see your workflows. */
export function WorkflowsPage() {
  const { organizationId = '', runId } = useParams()
  // `key` resets what is open or typed when switching.
  return runId ? (
    <OneWorkflow key={runId} organizationId={organizationId} runId={runId} />
  ) : (
    <NewWorkflow key={organizationId} organizationId={organizationId} />
  )
}

function NewWorkflow({ organizationId }: { organizationId: string }) {
  const navigate = useNavigate()
  const isWide = useIsWide()
  const { data: info, error } = useAIInfo(organizationId)
  const [showsList, setShowsList] = useState(false) // only matters on a small screen
  const list = <RunList organizationId={organizationId} onChoose={() => setShowsList(false)} />
  return (
    <Page
      title="New workflow"
      actions={
        !isWide && (
          <ActionButton icon="history" label="Your workflows" onClick={() => setShowsList(true)} />
        )
      }
    >
      <Columns
        side={
          isWide && (
            <SidePanel label="Your workflows" stays>
              <h2 className={`mb-1 ${PANEL_HEADING}`}>Your workflows</h2>
              {list}
            </SidePanel>
          )
        }
      >
        {error && <Problem>{error.message}</Problem>}
        {!info && !error && <p className="appears-late text-quiet">Loading…</p>}
        {info && (
          <StartForm
            organizationId={organizationId}
            info={info}
            onStarted={(id) => void navigate(`/organizations/${organizationId}/workflows/${id}`)}
          />
        )}
      </Columns>
      {showsList && !isWide && (
        <Sheet title="Your workflows" onClose={() => setShowsList(false)}>
          {list}
        </Sheet>
      )}
    </Page>
  )
}

function OneWorkflow({ organizationId, runId }: { organizationId: string; runId: string }) {
  const navigate = useNavigate()
  const isWide = useIsWide()
  const { data: run, error } = useRun(organizationId, runId)
  const listAddress = `/organizations/${organizationId}/workflows`
  const remove = useDeleteRun(organizationId, () => void navigate(listAddress, { replace: true }))
  const [isDeleting, setIsDeleting] = useState(false)
  // Next to the text on a wide screen, and on top of it on a smaller one.
  const [open, setOpen] = useState<'list' | 'sources' | 'steps' | null>(null)
  const [source, setSource] = useState<{ number: number }>()

  const askToDelete = () => {
    remove.reset()
    setIsDeleting(true)
  }
  const list = <RunList organizationId={organizationId} onChoose={() => setOpen(null)} />
  return (
    <Page
      title={run ? WORKFLOWS[run.type].result : 'Workflow'}
      backTo={isWide ? undefined : listAddress}
      actions={
        isWide ? (
          <>
            <ActionButton
              icon={open === 'list' ? 'close' : 'history'}
              label="All workflows"
              isOn={open === 'list'}
              aria-expanded={open === 'list'}
              onClick={() => setOpen(open === 'list' ? null : 'list')}
            />
            <ActionLink icon="plus" label="New workflow" isMain to={listAddress} />
          </>
        ) : (
          run && !isUnfinished(run) && (
            <ActionButton icon="trash" label="Delete" onClick={askToDelete} />
          )
        )
      }
    >
      <Columns
        side={
          isWide &&
          (open === 'list' ? (
            <SidePanel label="Your workflows" stays>
              <h2 className={`mb-1 ${PANEL_HEADING}`}>Your workflows</h2>
              {list}
            </SidePanel>
          ) : (
            run && (
              <SidePanel label="How it was made" stays>
                <h2 className={`mb-3.5 ${PANEL_HEADING}`}>How it was made</h2>
                <Steps run={run} />
                {run.citations.length > 0 && (
                  <section className="mt-3 border-t border-brand/20 pt-4">
                    <h2 className={`mb-1.5 ${PANEL_HEADING}`}>Sources</h2>
                    <SourceList citations={run.citations} shown={source} isShort />
                  </section>
                )}
              </SidePanel>
            )
          ))
        }
      >
        {error && <Problem>{error.message}</Problem>}
        {!run && !error && <p className="appears-late text-quiet">Loading…</p>}
        {run && (
          <RunText
            run={run}
            corner={
              isWide && (
                <button
                  type="button"
                  aria-label={isUnfinished(run) ? 'Stop and delete' : 'Delete'}
                  title={isUnfinished(run) ? 'Stop and delete' : 'Delete'}
                  onClick={askToDelete}
                  className="grid size-10 shrink-0 cursor-pointer place-items-center rounded-xl bg-brand-tint text-brand hover:bg-danger-tint hover:text-danger focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
                >
                  <Icon name="trash" />
                </button>
              )
            }
            onShowSource={(number) => {
              setSource({ number })
              setOpen('sources')
            }}
          />
        )}
        {run && !isWide && (
          <BelowText run={run} onDelete={askToDelete} onOpen={setOpen} />
        )}
      </Columns>
      {run && !isWide && open === 'steps' && (
        <Sheet title="How it was made" onClose={() => setOpen(null)}>
          <Steps run={run} />
        </Sheet>
      )}
      {run && !isWide && open === 'sources' && (
        <Sheet title="Sources" onClose={() => setOpen(null)}>
          <SourceList citations={run.citations} shown={source} />
        </Sheet>
      )}
      {run && isDeleting && (
        <Confirm
          title={isUnfinished(run) ? 'Stop this workflow?' : 'Delete this workflow?'}
          action={isUnfinished(run) ? 'Stop and delete' : 'Delete'}
          isDangerous
          isBusy={remove.isPending}
          error={remove.error}
          onConfirm={() => remove.mutate(runId)}
          onClose={() => setIsDeleting(false)}
        >
          <p className="wrap-anywhere">{runTitle(run)}</p>
          <p>
            <strong>
              {isUnfinished(run)
                ? 'It ends without a result, and is deleted.'
                : 'Its text and its steps are deleted. This cannot be undone.'}
            </strong>
          </p>
        </Confirm>
      )}
    </Page>
  )
}

/** On a small screen: the steps while it works, and after that two buttons at the bottom. */
function BelowText({
  run,
  onDelete,
  onOpen,
}: {
  run: RunDetail
  onDelete: () => void
  onOpen: (what: 'sources' | 'steps') => void
}): ReactNode {
  if (run.status !== 'succeeded') {
    return (
      <div className="mt-4 max-w-165">
        <section data-panel className="rounded-[1.125rem] bg-brand-tint p-5">
          <Steps run={run} />
        </section>
        {isUnfinished(run) && (
          <button
            type="button"
            onClick={onDelete}
            className={`mt-4.5 w-full ${buttonLook('danger')}`}
          >
            Stop and delete
          </button>
        )}
      </div>
    )
  }
  const { citations, steps } = run
  return (
    <div className="sticky bottom-0 -mx-4.5 mt-6 -mb-8 grid auto-cols-fr grid-flow-col gap-2.5 border-t border-ink/10 bg-white px-4.5 pt-3 pb-5 lg:-mb-7.5">
      {citations.length > 0 && (
        <button type="button" onClick={() => onOpen('sources')} className={buttonLook('light')}>
          <Icon name="documents" className="size-4.5" />
          {citations.length} {citations.length === 1 ? 'source' : 'sources'}
        </button>
      )}
      <button type="button" onClick={() => onOpen('steps')} className={buttonLook('light')}>
        <Icon name="workflows" className="size-4.5" />
        {steps.length} {steps.length === 1 ? 'step' : 'steps'}
      </button>
    </div>
  )
}
