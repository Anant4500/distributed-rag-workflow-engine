import { useNavigate, useParams } from 'react-router'

import { ErrorNote } from '../components/ui'
import { AINotice } from '../features/chat/AINotice'
import { useAIInfo } from '../features/chat/queries'
import { RunDetails } from '../features/workflows/RunDetails'
import { RunList } from '../features/workflows/RunList'
import { StartForm } from '../features/workflows/StartForm'

/** Start a workflow, watch its steps, and read its result. Only you can see your workflows. */
export function WorkflowsPage() {
  const { organizationId = '', runId } = useParams()
  const navigate = useNavigate()
  const { data: info, error } = useAIInfo(organizationId)
  if (error) return <ErrorNote>{error.message}</ErrorNote>
  if (!info) return <p className="text-sm text-slate-500">Loading…</p>

  const base = `/organizations/${organizationId}/workflows`
  return (
    <div className="space-y-6">
      <div className="space-y-2 text-sm">
        <AINotice
          info={info}
          subject="Workflows"
          usesBackup={false}
          testMode="A workflow only quotes some passages instead of writing a text."
        />
        <p className="text-slate-500">
          Only you can see the workflows that you start and their results.
        </p>
      </div>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-6 md:grid-cols-[16rem_minmax(0,1fr)]">
        <RunList key={organizationId} organizationId={organizationId} />
        {runId ? (
          <RunDetails
            key={runId}
            organizationId={organizationId}
            runId={runId}
            onDeleted={() => void navigate(base)}
          />
        ) : (
          <StartForm
            key={`start-${organizationId}`}
            organizationId={organizationId}
            info={info}
            onStarted={(id) => void navigate(`${base}/${id}`)}
          />
        )}
      </div>
    </div>
  )
}
