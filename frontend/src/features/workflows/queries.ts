import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, type Schema, unwrap } from '../../api/client'

export type Run = Schema<'RunResponse'>
export type RunDetail = Schema<'RunDetailResponse'>
export type Step = Schema<'StepResponse'>
export type WorkflowType = Schema<'WorkflowType'>

/** What each workflow needs to start. The server checks it again. */
export type StartRequest = { type: 'summarize'; body: Schema<'SummarizeDocument'> }

const RUNS_PATH = '/api/v1/organizations/{organization_id}/workflow-runs'
const RUN_PATH = '/api/v1/organizations/{organization_id}/workflow-runs/{run_id}'
const SUMMARIZE_PATH = '/api/v1/organizations/{organization_id}/workflows/summarize/runs'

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
  return useQuery({
    queryKey: [...runsKey(organizationId), runId],
    queryFn: async () =>
      unwrap(
        await api.GET(RUN_PATH, {
          params: { path: { organization_id: organizationId, run_id: runId } },
        }),
      ),
    retry: false,
    refetchInterval: (query) =>
      query.state.data && isUnfinished(query.state.data) ? 1000 : false,
  })
}

export function useStartRun(organizationId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ body }: StartRequest) => {
      const params = { path: { organization_id: organizationId } }
      return unwrap(await api.POST(SUMMARIZE_PATH, { params, body }))
    },
    onSuccess: (run) => queryClient.setQueryData([...runsKey(organizationId), run.id], run),
    // Also after an error: maybe a workflow that was started in another tab is still running.
    onSettled: () => queryClient.invalidateQueries({ queryKey: runsKey(organizationId), exact: true }),
  })
}

export function useDeleteRun(organizationId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (runId: string) =>
      unwrap(
        await api.DELETE(RUN_PATH, {
          params: { path: { organization_id: organizationId, run_id: runId } },
        }),
      ),
    onSettled: () => queryClient.invalidateQueries({ queryKey: runsKey(organizationId), exact: true }),
  })
}
