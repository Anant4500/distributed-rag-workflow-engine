import { useState } from 'react'

import { Button, Card, ErrorNote } from '../../components/ui'
import type { AIInfo } from '../chat/queries'
import { DocumentPicker } from './DocumentPicker'
import { useStartRun } from './queries'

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
  const [documentIds, setDocumentIds] = useState<string[]>([])
  const [documentId] = documentIds

  return (
    <Card>
      <form
        className="space-y-5"
        onSubmit={(event) => {
          event.preventDefault()
          if (!documentId) return
          start.mutate(
            { type: 'summarize', body: { document_id: documentId } },
            { onSuccess: (run) => onStarted(run.id) },
          )
        }}
      >
        <div>
          <h2 className="text-lg font-semibold">Summarize a document</h2>
          <p className="mt-1 text-sm text-slate-600">
            Reads the whole document, unlike the chat, which sees only the passages that fit a
            question.
          </p>
        </div>
        <DocumentPicker
          organizationId={organizationId}
          isExternal={info.is_external}
          chosen={documentIds}
          onChange={setDocumentIds}
        />
        {start.error && <ErrorNote>{start.error.message}</ErrorNote>}
        <Button type="submit" disabled={!documentId || start.isPending}>
          {start.isPending ? 'Starting…' : 'Start'}
        </Button>
      </form>
    </Card>
  )
}
