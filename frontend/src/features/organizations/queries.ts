import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useParams } from 'react-router'

import { api, type Schema, unwrap } from '../../api/client'
import type { Color } from '../../colors'
import { useAuth } from '../auth/AuthContext'

export type Member = Schema<'MemberResponse'>
export type Role = Schema<'Role'>
export type Organization = Schema<'OrganizationResponse'>

const ORGANIZATIONS = ['organizations']
const MEMBERS_PATH = '/api/v1/organizations/{organization_id}/members'
const MEMBER_PATH = '/api/v1/organizations/{organization_id}/members/{user_id}'

/** `refetchInterval` in milliseconds, for a page where a new one can appear at any moment. */
export function useOrganizations(refetchInterval: number | false = false) {
  const { status } = useAuth()
  return useQuery({
    enabled: status === 'signed-in',
    queryKey: ORGANIZATIONS,
    queryFn: async () => unwrap(await api.GET('/api/v1/organizations')),
    refetchInterval,
  })
}

/** The one in the address. `RequireOrganization` shows its pages only to people who are in it. */
export function useCurrentOrganization() {
  const { organizationId } = useParams()
  const { data: organizations } = useOrganizations()
  return organizations?.find(({ id }) => id === organizationId)
}

export function useCreateOrganization() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (name: string) =>
      unwrap(await api.POST('/api/v1/organizations', { body: { name } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ORGANIZATIONS }),
  })
}

export function useChangeColor(organizationId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (color: Color) =>
      unwrap(
        await api.PATCH('/api/v1/organizations/{organization_id}', {
          params: { path: { organization_id: organizationId } },
          body: { color },
        }),
      ),
    onSuccess: (changed) =>
      queryClient.setQueryData<Organization[]>(ORGANIZATIONS, (all) =>
        all?.map((organization) => (organization.id === changed.id ? changed : organization)),
      ),
  })
}

export function useMembers(organizationId: string) {
  return useQuery({
    queryKey: [...ORGANIZATIONS, organizationId, 'members'],
    queryFn: async () =>
      unwrap(
        await api.GET(MEMBERS_PATH, { params: { path: { organization_id: organizationId } } }),
      ),
    retry: false,
  })
}

/**
 * Change or remove a member. Refetches everything, as your own role may have changed. `onRemoved`
 * comes first and is waited for, so that people who leave are not on a page that they may no longer see.
 */
export function useMemberActions(
  organizationId: string,
  onRemoved: (userId: string) => void | Promise<void>,
) {
  const queryClient = useQueryClient()
  const onSuccess = () => queryClient.invalidateQueries({ queryKey: ORGANIZATIONS })
  const path = { organization_id: organizationId }

  const changeRole = useMutation({
    mutationFn: async ({ userId, role }: { userId: string; role: Role }) =>
      unwrap(
        await api.PATCH(MEMBER_PATH, {
          params: { path: { ...path, user_id: userId } },
          body: { role },
        }),
      ),
    onSuccess,
  })
  const remove = useMutation({
    mutationFn: async (userId: string) =>
      unwrap(await api.DELETE(MEMBER_PATH, { params: { path: { ...path, user_id: userId } } })),
    onSuccess: async (_, userId) => {
      await onRemoved(userId)
      await onSuccess()
    },
  })
  return { changeRole, remove }
}
