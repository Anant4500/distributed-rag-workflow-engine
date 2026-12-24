import type { IconName } from '../../components/Icon'
import { modelName } from '../chat/providers'
import type { Run, Step, WorkflowType } from './queries'

export const WORKFLOWS: Record<
  WorkflowType,
  { label: string; icon: IconName; explanation: string; start: string; result: string }
> = {
  summarize: {
    label: 'Summarize',
    icon: 'summarize',
    explanation: 'Reads one whole document',
    start: 'Start summarizing',
    result: 'Summary',
  },
  compare: {
    label: 'Compare',
    icon: 'compare',
    explanation: 'Says what is different and the same in 2 or 3 documents',
    start: 'Start comparing',
    result: 'Comparison',
  },
  report: {
    label: 'Report',
    icon: 'report',
    explanation: 'Searches all documents for a topic',
    start: 'Write the report',
    result: 'Report',
  },
}

const DELETED = 'a deleted document'

/** What the workflow is about, such as "policy.txt". */
export function runSubject(run: Run): string {
  if (run.type === 'report') return run.topic ?? ''
  const names = run.documents.map((document) => document.filename ?? DELETED)
  if (names.length < 3) return names.join(' and ') || DELETED
  return `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`
}

/** The same with the kind of workflow, such as "Summary of policy.txt". */
export function runTitle(run: Run): string {
  const { result } = WORKFLOWS[run.type]
  return run.type === 'report' ? `${result}: ${runSubject(run)}` : `${result} of ${runSubject(run)}`
}

/** One step in plain words. */
export function stepTitle(step: Step, type: WorkflowType): string {
  switch (step.action) {
    case 'read':
      return `Read ${step.document?.filename ?? DELETED}`
    case 'plan':
      return 'Suggest what to search for'
    case 'search':
      return `Search for “${step.search ?? ''}”`
    case 'take_notes':
      return `Take notes on part ${step.part} of ${step.parts}`
    case 'write':
      return `Write the ${WORKFLOWS[type].result.toLowerCase()}`
  }
}

/** What a step found or read, who worked on it, how long, and with how much text. */
export function stepFacts(step: Step): string {
  const facts = []
  if (step.passages !== null) facts.push(step.passages === 1 ? '1 passage' : `${step.passages} passages`)
  if (step.provider) {
    facts.push(step.provider === 'fake' ? 'Test mode' : modelName(step.model ?? ''))
    // Reading and searching take no time that anybody would notice.
    if (step.duration_ms !== null) facts.push(formatDuration(step.duration_ms))
  }
  if (step.prompt_tokens !== null && step.completion_tokens !== null) {
    facts.push(`${(step.prompt_tokens + step.completion_tokens).toLocaleString('en-GB')} tokens`)
  }
  return facts.join(', ')
}

export function formatDuration(milliseconds: number): string {
  if (milliseconds < 100) return 'less than 0.1 seconds'
  if (milliseconds < 59_950) return `${(milliseconds / 1000).toFixed(1)} seconds`
  const seconds = Math.round(milliseconds / 1000)
  return `${Math.floor(seconds / 60)} min ${seconds % 60} s`
}
