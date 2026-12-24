import { useQuery } from '@tanstack/react-query'

import { api, type Schema } from '../../api/client'

export type ReadinessReport = Schema<'ReadinessResponse'>

function isReadinessReport(value: unknown): value is ReadinessReport {
  return typeof value === 'object' && value !== null && 'checks' in value && 'status' in value
}

/**
 * Polls GET /ready every 10 seconds.
 *
 * A 503 is still a useful answer: the body says which dependency is down, so it is returned as
 * data. Only a response without a readiness report (API down, proxy error, network failure)
 * becomes a query error.
 */
const REQUEST_TIMEOUT_MS = 5_000

export function useReadiness() {
  return useQuery({
    queryKey: ['system', 'readiness'],
    queryFn: async ({ signal }): Promise<ReadinessReport> => {
      // Give up after 5 s: if the API host is unreachable, the request might otherwise hang
      // for a long time and the page would show "Checking…" forever. `signal` also cancels
      // the request if the component unmounts.
      let result
      try {
        result = await api.GET('/ready', {
          signal: AbortSignal.any([signal, AbortSignal.timeout(REQUEST_TIMEOUT_MS)]),
        })
      } catch (cause) {
        if (cause instanceof DOMException && cause.name === 'TimeoutError') {
          throw new Error(`It did not answer within ${REQUEST_TIMEOUT_MS / 1000} seconds.`)
        }
        throw new Error('Please check your internet connection.')
      }
      const { data, error, response } = result
      const report: unknown = data ?? error
      if (!isReadinessReport(report)) {
        throw new Error(`It gave no useful answer (HTTP ${response.status}).`)
      }
      return report
    },
    refetchInterval: 10_000,
    retry: false,
  })
}
