import { useState } from 'react'

import { Button, Card, ErrorNote, TextField } from '../../components/ui'
import type { AIInfo } from '../chat/queries'
import { DocumentPicker } from './DocumentPicker'
import { WORKFLOWS } from './labels'
import { type StartRequest, useStartRun } from './queries'

type Type = StartRequest['type']

const TYPES: Record<Type, { title: string; explanation: string; documents: [number, number] }> = {
  summarize: {
    title: 'Summarize a document',
    explanation:
      'Reads the whole document, unlike the chat, which sees only the passages that fit a question.',
    documents: [1, 1],
  },
  compare: {
    title: 'Compare documents',
    explanation:
      'Reads two or three whole documents and says what is different and what is the same.',
    documents: [2, 3],
  },
  report: {
    title: 'Write a report',
    explanation:
      'Searches all documents for a topic, several times, and writes a report about what was found.',
    documents: [0, 0],
  },
}

export function StartForm({
  organizationId,
  info,
  onStarted,
}: {
  organizationId: string
  info: AIInfo
  onStarted: (runId: string) => void
}) {
  const start = useStartRun(organizationId)
  const [type, setType] = useState<Type>('summarize')
  const [documentIds, setDocumentIds] = useState<string[]>([])
  const [topic, setTopic] = useState('')
  const { title, explanation, documents } = TYPES[type]
  const [least, most] = documents
  const isReady =
    type === 'report'
      ? topic.trim().length >= 3 && info.searchable_documents > 0
      : documentIds.length >= least && documentIds.length <= most

  function choose(next: Type) {
    start.reset()
    setType(next)
    setDocumentIds(documentIds.slice(0, TYPES[next].documents[1]))
  }

  function request(): StartRequest {
    switch (type) {
      case 'summarize':
        return { type, body: { document_id: documentIds[0]! } }
      case 'compare':
        return { type, body: { document_ids: documentIds, topic: topic.trim() || null } }
      case 'report':
        return { type, body: { topic: topic.trim() } }
    }
  }

  return (
    <Card>
      <form
        className="space-y-5"
        onSubmit={(event) => {
          event.preventDefault()
          if (isReady) start.mutate(request(), { onSuccess: (run) => onStarted(run.id) })
        }}
      >
        <div role="group" aria-label="Kind of workflow" className="flex flex-wrap gap-2">
          {(Object.keys(TYPES) as Type[]).map((key) => (
            <button
              key={key}
              type="button"
              aria-pressed={key === type}
              onClick={() => choose(key)}
              className={`rounded-full border px-4 py-1.5 text-sm font-medium ${
                key === type
                  ? 'border-slate-900 bg-slate-900 text-white'
                  : 'border-slate-300 text-slate-700 hover:bg-slate-100'
              }`}
            >
              {WORKFLOWS[key].label}
            </button>
          ))}
        </div>
        <div>
          <h2 className="text-lg font-semibold">{title}</h2>
          <p className="mt-1 text-sm text-slate-600">{explanation}</p>
        </div>
        {type === 'report' ? (
          <p className="text-sm text-slate-600">
            {info.searchable_documents} document(s) will be searched.
            {info.excluded_documents > 0 &&
              ` ${info.excluded_documents} not searched, because external AI is not allowed for them or they need to be processed again.`}
          </p>
        ) : (
          <DocumentPicker
            organizationId={organizationId}
            isExternal={info.is_external}
            max={most}
            chosen={documentIds}
            onChange={setDocumentIds}
          />
        )}
        {type !== 'summarize' && (
          <TextField
            label={type === 'report' ? 'Topic' : 'Topic (optional)'}
            hint={
              type === 'report'
                ? 'For example “paid leave and sick notes”.'
                : 'For example “paid leave”. Without a topic, everything is compared.'
            }
            required={type === 'report'}
            minLength={3}
            maxLength={300}
            value={topic}
            onChange={(event) => setTopic(event.target.value)}
          />
        )}
        {start.error && <ErrorNote>{start.error.message}</ErrorNote>}
        <Button type="submit" disabled={!isReady || start.isPending}>
          {start.isPending ? 'Starting…' : 'Start'}
        </Button>
      </form>
    </Card>
  )
}
