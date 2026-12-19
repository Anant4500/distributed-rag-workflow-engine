import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, type Schema, unwrap } from '../../api/client'

export type Member = Schema<'MemberResponse'>
export type Role = Schema<'Role'>

const ORGANIZATIONS = ['organizations']
const MEMBERS_PATH = '/api/v1/organizations/{organization_id}/members'
const MEMBER_PATH = '/api/v1/organizations/{organization_id}/members/{user_id}'

export function useOrganizations() {
  return useQuery({
    queryKey: ORGANIZATIONS,
    queryFn: async () => unwrap(await api.GET('/api/v1/organizations')),
  })
}

export function useCreateOrganization() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (name: string) =>
      unwrap(await api.POST('/api/v1/organizations', { body: { name } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ORGANIZATIONS }),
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

/** Add, change or remove a member. Refetches everything, as your own role may have changed. */
export function useMemberActions(organizationId: string) {
  const queryClient = useQueryClient()
  const onSuccess = () => queryClient.invalidateQueries({ queryKey: ORGANIZATIONS })
  const path = { organization_id: organizationId }

  const add = useMutation({
    mutationFn: async (body: Schema<'MemberAdd'>) =>
      unwrap(await api.POST(MEMBERS_PATH, { params: { path }, body })),
    onSuccess,
  })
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
    onSuccess,
  })
  return { add, changeRole, remove }
}
