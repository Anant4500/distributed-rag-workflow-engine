import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, type Schema, unwrap } from '../../api/client'

export type Conversation = Schema<'ConversationResponse'>
export type ChatMessage = Schema<'MessageResponse'>
export type AIInfo = Schema<'AIInfoResponse'>

const CONVERSATIONS_PATH = '/api/v1/organizations/{organization_id}/conversations'
const CONVERSATION_PATH =
  '/api/v1/organizations/{organization_id}/conversations/{conversation_id}'
const MESSAGES_PATH =
  '/api/v1/organizations/{organization_id}/conversations/{conversation_id}/messages'

/** Documents change it as well: it counts those that a question may use. */
export const aiInfoKey = (organizationId: string) => ['organizations', organizationId, 'ai-info']

const chatKey = (organizationId: string) => ['organizations', organizationId, 'conversations']

/** Which model answers, and how many documents it may use. */
export function useAIInfo(organizationId: string) {
  return useQuery({
    queryKey: aiInfoKey(organizationId),
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/organizations/{organization_id}/ai-info', {
          params: { path: { organization_id: organizationId } },
        }),
      ),
    retry: false,
  })
}

export function useConversations(organizationId: string) {
  return useQuery({
    queryKey: chatKey(organizationId),
    queryFn: async () =>
      unwrap(
        await api.GET(CONVERSATIONS_PATH, { params: { path: { organization_id: organizationId } } }),
      ),
    retry: false,
  })
}

export function useMessages(organizationId: string, conversationId: string | undefined) {
  return useQuery({
    queryKey: [...chatKey(organizationId), conversationId],
    queryFn: async () =>
      unwrap(
        await api.GET(MESSAGES_PATH, {
          params: {
            path: { organization_id: organizationId, conversation_id: conversationId ?? '' },
          },
        }),
      ),
    enabled: conversationId !== undefined,
    retry: false,
  })
}

export function useCreateConversation(organizationId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (title: string) =>
      unwrap(
        await api.POST(CONVERSATIONS_PATH, {
          params: { path: { organization_id: organizationId } },
          body: { title },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: chatKey(organizationId) }),
  })
}

export function useConversationActions(organizationId: string) {
  const queryClient = useQueryClient()
  // `exact`: only the list. Also after an error: the chat may have been deleted in another tab.
  const onSettled = () =>
    queryClient.invalidateQueries({ queryKey: chatKey(organizationId), exact: true })
  const path = (conversationId: string) => ({
    path: { organization_id: organizationId, conversation_id: conversationId },
  })
  return {
    rename: useMutation({
      mutationFn: async ({ conversationId, title }: { conversationId: string; title: string }) =>
        unwrap(await api.PATCH(CONVERSATION_PATH, { params: path(conversationId), body: { title } })),
      onSettled,
    }),
    remove: useMutation({
      mutationFn: async (conversationId: string) =>
        unwrap(await api.DELETE(CONVERSATION_PATH, { params: path(conversationId) })),
      onSettled,
    }),
  }
}

export function useAsk(organizationId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({
      conversationId,
      question,
    }: {
      conversationId: string
      question: string
    }) =>
      unwrap(
        await api.POST(MESSAGES_PATH, {
          params: {
            path: { organization_id: organizationId, conversation_id: conversationId },
          },
          body: { question },
        }),
      ),
    onSuccess: (messages, { conversationId }) =>
      queryClient.setQueryData<ChatMessage[]>(
        [...chatKey(organizationId), conversationId],
        (old = []) => [...old, ...messages],
      ),
  })
}
