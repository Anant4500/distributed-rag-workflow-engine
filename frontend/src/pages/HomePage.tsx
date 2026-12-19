import { SystemStatusCard } from '../features/system/SystemStatusCard'

export function HomePage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Multi-Tenant RAG &amp; Agentic Workflow Engine</h1>
        <p className="mt-1 text-slate-600">
          Upload private documents, ask grounded questions with citations, and run safe AI
          workflows. Sign-in and organizations arrive in Week 2.
        </p>
      </div>
      <SystemStatusCard />
    </div>
  )
}
