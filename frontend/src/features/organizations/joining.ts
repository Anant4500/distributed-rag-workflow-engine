import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, type Schema, unwrap } from '../../api/client'

export type Invited = Schema<'InvitedResponse'>
export type Invitation = Schema<'InvitationResponse'>
export type Waiting = Schema<'WaitingResponse'>
export type MyRequest = Schema<'JoinRequestResponse'>

const MY_REQUESTS = ['join-requests']
const JOINING_PATH = '/api/v1/organizations/{organization_id}/joining'
const INVITATIONS_PATH = '/api/v1/organizations/{organization_id}/invitations'
const INVITATION_PATH = '/api/v1/organizations/{organization_id}/invitations/{invitation_id}'
const REQUESTS_PATH = '/api/v1/organizations/{organization_id}/join-requests'

/** The secret is behind the "#", which browsers never send to a server, so it is in no log. */
export const invitationLink = (secret: string) => `${window.location.origin}/invitation#${secret}`

// --- For people who join ------------------------------------------------------------------------

/** What a link is for. Asked only once, because each time counts. */
export function useInvitation(secret: string, enabled: boolean) {
  return useQuery({
    queryKey: ['invitation', secret],
    queryFn: async () =>
      unwrap(await api.POST('/api/v1/invitations/look-up', { body: { secret } })),
    enabled,
    retry: false,
    staleTime: Infinity,
  })
}

export function useAcceptInvitation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schema<'InvitationAccept'>) =>
      unwrap(await api.POST('/api/v1/invitations/accept', { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['organizations'] }),
  })
}

export function useMyRequests() {
  return useQuery({
    queryKey: MY_REQUESTS,
    queryFn: async () => unwrap(await api.GET('/api/v1/join-requests')),
    // Look again from time to time, but only while somebody is waiting for a decision.
    refetchInterval: (query) =>
      query.state.data?.some((request) => request.status === 'waiting') ? 15_000 : false,
  })
}

export function useMyRequestActions() {
  const queryClient = useQueryClient()
  const onSettled = () => queryClient.invalidateQueries({ queryKey: MY_REQUESTS })
  const ask = useMutation({
    mutationFn: async (organization_code: string) =>
      unwrap(await api.POST('/api/v1/join-requests', { body: { organization_code } })),
    onSettled,
  })
  const takeBack = useMutation({
    mutationFn: async (request_id: string) =>
      unwrap(
        await api.DELETE('/api/v1/join-requests/{request_id}', { params: { path: { request_id } } }),
      ),
    onSettled,
  })
  return { ask, takeBack }
}

// --- For owners and admins ----------------------------------------------------------------------

const key = (organizationId: string, name: string) => ['organizations', organizationId, name]

export const isOnItsWay = ({ email_status }: Invitation) =>
  email_status === 'queued' || email_status === 'sending'

/** `enabled`: not for members, whom the server refuses. */
export function useJoining(organizationId: string, enabled = true) {
  return useQuery({
    enabled,
    queryKey: key(organizationId, 'joining'),
    queryFn: async () =>
      unwrap(await api.GET(JOINING_PATH, { params: { path: { organization_id: organizationId } } })),
    retry: false,
  })
}

export function useInvitations(organizationId: string, enabled = true) {
  return useQuery({
    enabled,
    queryKey: key(organizationId, 'invitations'),
    queryFn: async () =>
      unwrap(
        await api.GET(INVITATIONS_PATH, { params: { path: { organization_id: organizationId } } }),
      ),
    retry: false,
    // Look again from time to time, but only while an email is on its way.
    refetchInterval: (query) => (query.state.data?.some(isOnItsWay) ? 4000 : false),
  })
}

export function useWaiting(organizationId: string, enabled = true) {
  return useQuery({
    enabled,
    queryKey: key(organizationId, 'join-requests'),
    queryFn: async () =>
      unwrap(
        await api.GET(REQUESTS_PATH, { params: { path: { organization_id: organizationId } } }),
      ),
    retry: false,
    refetchInterval: 30_000,
  })
}

export function useJoiningActions(organizationId: string) {
  const queryClient = useQueryClient()
  // Also after a failure: somebody else may have changed something in the meantime.
  const onSettled = () =>
    queryClient.invalidateQueries({ queryKey: ['organizations', organizationId] })
  const path = { organization_id: organizationId }

  const replaceId = useMutation({
    mutationFn: async () => unwrap(await api.POST(`${JOINING_PATH}/new-code`, { params: { path } })),
    onSettled,
  })
  const setOpen = useMutation({
    mutationFn: async (is_open: boolean) =>
      unwrap(await api.PATCH(JOINING_PATH, { params: { path }, body: { is_open } })),
    onSettled,
  })
  const invite = useMutation({
    mutationFn: async (body: Schema<'InvitationCreate'>) =>
      unwrap(await api.POST(INVITATIONS_PATH, { params: { path }, body })),
    onSettled,
  })
  const renew = useMutation({
    mutationFn: async (invitation_id: string) =>
      unwrap(
        await api.POST(`${INVITATION_PATH}/new-link`, { params: { path: { ...path, invitation_id } } }),
      ),
    onSettled,
  })
  const sendAgain = useMutation({
    mutationFn: async (invitation_id: string) =>
      unwrap(
        await api.POST(`${INVITATION_PATH}/send`, { params: { path: { ...path, invitation_id } } }),
      ),
    onSettled,
  })
  const cancel = useMutation({
    mutationFn: async (invitation_id: string) =>
      unwrap(await api.DELETE(INVITATION_PATH, { params: { path: { ...path, invitation_id } } })),
    onSettled,
  })
  const decide = useMutation({
    mutationFn: async (body: Schema<'Decision'>) =>
      unwrap(await api.POST(`${REQUESTS_PATH}/decide`, { params: { path }, body })),
    onSettled,
  })
  return { replaceId, setOpen, invite, renew, sendAgain, cancel, decide }
}
