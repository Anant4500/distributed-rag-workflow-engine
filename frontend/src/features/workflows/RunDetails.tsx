import { useState } from 'react'

import { CitedText, SourceList } from '../../components/Sources'
import { Card, ErrorNote, IconButton } from '../../components/ui'
import { modelName } from '../chat/providers'
import { formatDuration, RUN_STATUS, runTitle, stepFacts, stepTitle } from './labels'
import { isUnfinished, type RunDetail, type Step, useDeleteRun, useRun } from './queries'

export function RunDetails({
  organizationId,
  runId,
  onDeleted,
}: {
  organizationId: string
  runId: string
  onDeleted: () => void
}) {
  const { data: run, error } = useRun(organizationId, runId)
  const remove = useDeleteRun(organizationId)
  if (error) return <ErrorNote>{error.message}</ErrorNote>
  if (!run) return <p className="text-sm text-slate-500">Loading…</p>

  const title = runTitle(run)
  const status = RUN_STATUS[run.status]
  const action = isUnfinished(run) ? 'Stop and delete' : 'Delete'

  function removeRun() {
    const question = isUnfinished(run!)
      ? 'Stop this workflow and delete it?'
      : `Permanently delete "${title}"?`
    if (window.confirm(question)) remove.mutate(runId, { onSuccess: onDeleted })
  }

  return (
    <div className="space-y-6">
      <Card>
        <div className="flex items-start gap-3">
          <div className="min-w-0 grow">
            <h2 className="text-lg font-semibold break-words">{title}</h2>
            <p className="mt-1 text-sm text-slate-500">
              Started {new Date(run.created_at).toLocaleString()}
              {run.started_at && run.completed_at && ` · took ${duration(run.started_at, run.completed_at)}`}
            </p>
          </div>
          <span
            role="status"
            className={`shrink-0 rounded-full px-2 py-0.5 text-xs ${status.style}`}
          >
            {status.label}
          </span>
          <IconButton
            label={action}
            path="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"
            disabled={remove.isPending}
            onClick={removeRun}
          />
        </div>
        {remove.error && <ErrorNote>{remove.error.message}</ErrorNote>}
        {run.type === 'compare' && (
          // The result names the documents like this, because filenames are never sent to a model.
          <ul className="mt-4 space-y-1 text-sm">
            {run.documents.map((document, index) => (
              <li key={document.id} className="break-words">
                <span className="font-medium">Document {index + 1}:</span>{' '}
                {document.filename ?? 'deleted'}
              </li>
            ))}
            {run.topic && (
              <li className="break-words">
                <span className="font-medium">Topic:</span> {run.topic}
              </li>
            )}
          </ul>
        )}
        <h3 className="mt-5 mb-2 text-sm font-medium text-slate-700">Steps</h3>
        {run.steps.length === 0 && (
          <p className="text-sm text-slate-500">
            {isUnfinished(run) ? 'Waiting for a free worker…' : 'It ended before the first step.'}
          </p>
        )}
        <ol className="space-y-2">
          {run.steps.map((step) => (
            <StepRow key={step.position} step={step} type={run.type} />
          ))}
        </ol>
        {run.error && (
          <div className="mt-4">
            <ErrorNote>{run.error}</ErrorNote>
          </div>
        )}
      </Card>
      {run.status === 'succeeded' && <Result run={run} />}
    </div>
  )
}

const MARKS: Record<Step['status'], { sign: string; label: string; style: string }> = {
  queued: { sign: '○', label: 'Waiting', style: 'text-slate-400' },
  running: { sign: '●', label: 'Running', style: 'animate-pulse text-blue-700 motion-reduce:animate-none' },
  succeeded: { sign: '✓', label: 'Done', style: 'text-green-700' },
  failed: { sign: '✕', label: 'Failed', style: 'text-red-700' },
}

function StepRow({ step, type }: { step: Step; type: RunDetail['type'] }) {
  const mark = MARKS[step.status]
  const facts = stepFacts(step)
  return (
    <li className="flex gap-3 text-sm">
      <span className={`w-4 shrink-0 text-center ${mark.style}`}>
        <span aria-hidden="true">{mark.sign}</span>
        <span className="sr-only">{mark.label}:</span>
      </span>
      <span className="min-w-0 grow break-words">
        {stepTitle(step, type)}
        {facts && <span className="block text-xs text-slate-500">{facts}</span>}
      </span>
    </li>
  )
}

function Result({ run }: { run: RunDetail }) {
  const [shown, setShown] = useState<{ number: number }>()
  const writer = run.steps.findLast((step) => step.action === 'write')
  return (
    <Card>
      <div className="max-w-prose space-y-4 text-sm">
        {run.sections.map((section, index) => (
          <section key={index} className="space-y-1">
            {section.heading && <h3 className="text-base font-semibold break-words">{section.heading}</h3>}
            <CitedText
              text={section.text}
              citations={run.citations}
              onShow={(number) => setShown({ number })}
            />
          </section>
        ))}
        {run.notes.map((note, index) => (
          <p key={index} role="note" className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-amber-950">
            {note}
          </p>
        ))}
        {run.sections.length > 0 && writer?.provider && (
          <p className="text-xs text-slate-500">
            {writer.provider === 'fake'
              ? 'Written in test mode'
              : `Written by ${modelName(writer.model ?? '')}. It can contain mistakes: please compare it with the sources.`}
          </p>
        )}
        <SourceList citations={run.citations} shown={shown} />
      </div>
    </Card>
  )
}

function duration(from: string, to: string): string {
  return formatDuration(new Date(to).getTime() - new Date(from).getTime())
}
