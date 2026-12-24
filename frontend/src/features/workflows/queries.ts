import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, type Schema, unwrap } from '../../api/client'

export type Run = Schema<'RunResponse'>
export type RunDetail = Schema<'RunDetailResponse'>
export type Step = Schema<'StepResponse'>
export type WorkflowType = Schema<'WorkflowType'>

/** What each workflow needs to start. The server checks it again. */
export type StartRequest =
  | { type: 'summarize'; body: Schema<'SummarizeDocument'> }
  | { type: 'compare'; body: Schema<'CompareDocuments'> }
  | { type: 'report'; body: Schema<'CreateReport'> }

const RUNS_PATH = '/api/v1/organizations/{organization_id}/workflow-runs'
const RUN_PATH = '/api/v1/organizations/{organization_id}/workflow-runs/{run_id}'
const SUMMARIZE_PATH = '/api/v1/organizations/{organization_id}/workflows/summarize/runs'
const COMPARE_PATH = '/api/v1/organizations/{organization_id}/workflows/compare/runs'
const REPORT_PATH = '/api/v1/organizations/{organization_id}/workflows/report/runs'

const runsKey = (organizationId: string) => ['organizations', organizationId, 'workflow-runs']

/** Still being worked on, so it will change without the user doing anything. */
export const isUnfinished = (run: Run) => run.status === 'queued' || run.status === 'running'

export function useRuns(organizationId: string) {
  return useQuery({
    queryKey: runsKey(organizationId),
    queryFn: async () =>
      unwrap(await api.GET(RUNS_PATH, { params: { path: { organization_id: organizationId } } })),
    retry: false,
    refetchInterval: (query) => (query.state.data?.some(isUnfinished) ? 2000 : false),
  })
}

export function useRun(organizationId: string, runId: string) {
  const queryClient = useQueryClient()
  return useQuery({
    queryKey: [...runsKey(organizationId), runId],
    queryFn: async () => {
      const run = unwrap(
        await api.GET(RUN_PATH, {
          params: { path: { organization_id: organizationId, run_id: runId } },
        }),
      )
      // The list asks less often, and should not say "Running" next to a finished workflow.
      queryClient.setQueryData<Run[]>(runsKey(organizationId), (runs) =>
        runs?.map((item) => (item.id === run.id ? { ...item, status: run.status } : item)),
      )
      return run
    },
    retry: false,
    refetchInterval: (query) =>
      query.state.data && isUnfinished(query.state.data) ? 1000 : false,
  })
}

export function useStartRun(organizationId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ type, body }: StartRequest) => {
      const params = { path: { organization_id: organizationId } }
      switch (type) {
        case 'summarize':
          return unwrap(await api.POST(SUMMARIZE_PATH, { params, body }))
        case 'compare':
          return unwrap(await api.POST(COMPARE_PATH, { params, body }))
        case 'report':
          return unwrap(await api.POST(REPORT_PATH, { params, body }))
      }
    },
    onSuccess: (run) => queryClient.setQueryData([...runsKey(organizationId), run.id], run),
    // Also after an error: maybe a workflow that was started in another tab is still running.
    onSettled: () => queryClient.invalidateQueries({ queryKey: runsKey(organizationId), exact: true }),
  })
}

/** `onDeleted` must leave the page of this workflow, before it is looked up once more. */
export function useDeleteRun(organizationId: string, onDeleted: () => void) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (runId: string) =>
      unwrap(
        await api.DELETE(RUN_PATH, {
          params: { path: { organization_id: organizationId, run_id: runId } },
        }),
      ),
    onSuccess: onDeleted,
    onSettled: () => queryClient.invalidateQueries({ queryKey: runsKey(organizationId), exact: true }),
  })
}
