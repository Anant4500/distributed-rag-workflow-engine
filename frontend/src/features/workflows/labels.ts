import { modelName } from '../chat/providers'
import type { Run, Step, WorkflowType } from './queries'

export const WORKFLOWS: Record<WorkflowType, { label: string; result: string }> = {
  summarize: { label: 'Summarize', result: 'summary' },
  compare: { label: 'Compare', result: 'comparison' },
  report: { label: 'Report', result: 'report' },
}

export const RUN_STATUS: Record<Run['status'], { label: string; style: string }> = {
  queued: { label: 'Waiting', style: 'bg-slate-100 text-slate-700' },
  running: { label: 'Running…', style: 'bg-blue-100 text-blue-800' },
  succeeded: { label: 'Finished', style: 'bg-green-100 text-green-800' },
  failed: { label: 'Failed', style: 'bg-red-100 text-red-800' },
}

const DELETED = 'a deleted document'

/** What the workflow is about, such as "Summary of policy.txt". */
export function runTitle(run: Run): string {
  const names = run.documents.map((document) => document.filename ?? DELETED)
  if (run.type === 'summarize') return `Summary of ${names[0] ?? DELETED}`
  if (run.type === 'compare') return `Comparison of ${names.join(' and ')}`
  return `Report: ${run.topic ?? ''}`
}

const passages = (count: number | null) =>
  count === null ? '' : count === 1 ? ' (1 passage)' : ` (${count} passages)`

/** One step in plain words. */
export function stepTitle(step: Step, type: WorkflowType): string {
  switch (step.action) {
    case 'read':
      return `Read ${step.document?.filename ?? DELETED}${passages(step.passages)}`
    case 'plan':
      return 'Suggest what to search for'
    case 'search':
      return `Search for “${step.search ?? ''}”${passages(step.passages)}`
    case 'take_notes':
      return `Take notes on part ${step.part} of ${step.parts}${passages(step.passages)}`
    case 'write':
      return `Write the ${WORKFLOWS[type].result}`
  }
}

/** Who worked on a step, how long, and with how much text. */
export function stepFacts(step: Step): string {
  const facts = []
  if (step.provider) facts.push(step.provider === 'fake' ? 'Test mode' : modelName(step.model ?? ''))
  if (step.duration_ms !== null) facts.push(formatDuration(step.duration_ms))
  if (step.prompt_tokens !== null && step.completion_tokens !== null) {
    facts.push(`${(step.prompt_tokens + step.completion_tokens).toLocaleString()} tokens`)
  }
  return facts.join(' · ')
}

export function formatDuration(milliseconds: number): string {
  if (milliseconds < 100) return 'under 0.1 s'
  if (milliseconds < 60_000) return `${(milliseconds / 1000).toFixed(1)} s`
  const seconds = Math.round(milliseconds / 1000)
  return `${Math.floor(seconds / 60)} min ${seconds % 60} s`
}
