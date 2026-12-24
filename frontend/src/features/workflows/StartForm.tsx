import { useId, useState } from 'react'

import { buttonLook } from '../../components/buttonLook'
import { Problem } from '../../components/fields'
import { Icon } from '../../components/Icon'
import { AINotice } from '../chat/AINotice'
import type { AIInfo } from '../chat/queries'
import { SearchedDocuments } from '../chat/SearchedDocuments'
import { DocumentPicker } from './DocumentPicker'
import { WORKFLOWS } from './labels'
import { type StartRequest, useStartRun } from './queries'

type Type = StartRequest['type']

/** The least and the most documents to choose. A report searches all of them. */
const DOCUMENTS: Record<Type, [number, number]> = { summarize: [1, 1], compare: [2, 3], report: [0, 0] }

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
  const topicId = useId()
  const [least, most] = DOCUMENTS[type]
  const isReport = type === 'report'
  const isReady = isReport
    ? topic.trim().length >= 3 && info.searchable_documents > 0
    : documentIds.length >= least && documentIds.length <= most

  function choose(next: Type) {
    start.reset()
    setType(next)
    setDocumentIds(documentIds.slice(0, DOCUMENTS[next][1]))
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
    <form
      onSubmit={(event) => {
        event.preventDefault()
        if (isReady) start.mutate(request(), { onSuccess: (run) => onStarted(run.id) })
      }}
    >
      <div role="group" aria-label="Kind of workflow" className="grid grid-cols-3 gap-2.25 md:gap-3">
        {(Object.keys(DOCUMENTS) as Type[]).map((key) => (
          <button
            key={key}
            type="button"
            aria-pressed={key === type}
            onClick={() => choose(key)}
            className="group flex cursor-pointer flex-col items-center rounded-2xl bg-brand-tint px-2 pt-3.25 pb-3 hover:bg-brand/12 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand aria-pressed:bg-brand aria-pressed:text-white md:items-start md:rounded-[1.125rem] md:px-4.5 md:pt-4.25 md:pb-4.5 md:text-left"
          >
            <Icon
              name={WORKFLOWS[key].icon}
              className="mb-1 size-6 text-brand group-aria-pressed:text-white md:mb-2"
            />
            <strong className="font-display text-[0.97rem] md:text-[1.19rem]">
              {WORKFLOWS[key].label}
            </strong>
            <span className="mt-0.75 text-[0.84rem] leading-[1.45] text-quiet group-aria-pressed:text-white/90 max-md:hidden">
              {WORKFLOWS[key].explanation}
            </span>
          </button>
        ))}
      </div>
      <p className="mt-3.5 text-[0.9rem] text-quiet md:hidden">{WORKFLOWS[type].explanation}.</p>
      <div className="mt-5 space-y-5.5 md:mt-6.5">
        {isReport ? (
          <p className="text-[0.9rem] text-pretty text-quiet">
            <SearchedDocuments info={info} organizationId={organizationId} />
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
          <div>
            <label htmlFor={topicId} className="mb-1.5 block text-[0.97rem] font-bold">
              Topic{' '}
              {!isReport && (
                <span className="ml-1.5 text-[0.84rem] font-normal text-quiet">
                  Optional
                  <span className="max-md:hidden">. Without a topic, everything is compared.</span>
                </span>
              )}
            </label>
            <input
              id={topicId}
              required={isReport}
              minLength={3}
              maxLength={300}
              placeholder={
                isReport ? 'For example “paid leave and sick notes”' : 'For example “paid leave”'
              }
              value={topic}
              onChange={(event) => setTopic(event.target.value)}
              className="h-12 w-full rounded-[0.875rem] bg-brand-tint px-4.5 outline-none placeholder:text-quiet focus:outline-2 focus:outline-brand"
            />
          </div>
        )}
        {start.error && <Problem>{start.error.message}</Problem>}
        <button
          type="submit"
          disabled={!isReady || start.isPending}
          className={`max-md:w-full ${buttonLook('main')} h-11.5 px-6.5`}
        >
          {start.isPending ? 'Please wait…' : WORKFLOWS[type].start}
        </button>
        <AINotice
          info={info}
          subject="Workflows"
          usesBackup={false}
          testMode="A workflow only quotes some passages instead of writing a text."
        />
      </div>
    </form>
  )
}
