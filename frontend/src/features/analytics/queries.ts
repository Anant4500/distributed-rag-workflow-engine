import { keepPreviousData, useQuery } from '@tanstack/react-query'

import { api, type Schema, unwrap } from '../../api/client'

export type Analytics = Schema<'AnalyticsResponse'>
export type QuestionStats = Schema<'QuestionStats'>
export type Outcomes = Schema<'Outcomes'>
export type Reason = Schema<'Reason'>

export const PERIODS = ['7', '30', '90'] as const
export type Period = (typeof PERIODS)[number]

export function useAnalytics(organizationId: string, days: Period) {
  return useQuery({
    queryKey: ['organizations', organizationId, 'analytics', days],
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/organizations/{organization_id}/analytics', {
          params: {
            path: { organization_id: organizationId },
            // A day begins at midnight on the reader's clock. JavaScript counts the other way
            // round: it says -330 for India, which is 330 minutes ahead of UTC.
            query: { days, utc_offset_minutes: -new Date().getTimezoneOffset() },
          },
        }),
      ),
    placeholderData: keepPreviousData, // keep the old numbers visible while the new ones load
    retry: false,
  })
}
