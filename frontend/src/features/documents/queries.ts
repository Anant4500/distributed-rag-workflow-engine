import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, type Schema, unwrap } from '../../api/client'

export type Document = Schema<'DocumentResponse'>

export const PAGE_SIZE = 20

const DOCUMENTS_PATH = '/api/v1/organizations/{organization_id}/documents'
const DOCUMENT_PATH = '/api/v1/organizations/{organization_id}/documents/{document_id}'
const RETRY_PATH = '/api/v1/organizations/{organization_id}/documents/{document_id}/retry'
const EXTERNAL_AI_PATH =
  '/api/v1/organizations/{organization_id}/documents/{document_id}/external-ai'
const DOWNLOAD_PATH = '/api/v1/organizations/{organization_id}/documents/{document_id}/download'

/** Still being worked on, so its status will change without the user doing anything. */
const isBusy = (document: Document) =>
  document.status === 'uploaded' || document.status === 'processing'

/** The organization is part of the key, so one tenant's cached list is never shown for another. */
const documentsKey = (organizationId: string) => ['organizations', organizationId, 'documents']

export function useDocuments(organizationId: string, page: number) {
  return useQuery({
    queryKey: [...documentsKey(organizationId), page],
    queryFn: async () =>
      unwrap(
        await api.GET(DOCUMENTS_PATH, {
          params: {
            path: { organization_id: organizationId },
            query: { limit: PAGE_SIZE, offset: page * PAGE_SIZE },
          },
        }),
      ),
    placeholderData: keepPreviousData, // keep the old page visible while the next one loads
    retry: false,
    // Ask for news every 2 seconds, but only while something is being processed.
    refetchInterval: (query) => (query.state.data?.items.some(isBusy) ? 2000 : false),
  })
}

/** The newest 100 documents in one list, to choose from. */
export function useAllDocuments(organizationId: string) {
  return useQuery({
    queryKey: [...documentsKey(organizationId), 'all'],
    queryFn: async () =>
      unwrap(
        await api.GET(DOCUMENTS_PATH, {
          params: { path: { organization_id: organizationId }, query: { limit: 100, offset: 0 } },
        }),
      ),
    retry: false,
    refetchInterval: (query) => (query.state.data?.items.some(isBusy) ? 2000 : false),
  })
}

export function useDocumentActions(organizationId: string) {
  const queryClient = useQueryClient()
  // Also after a failure: someone else may have changed the list in the meantime.
  // `ai-info` counts the documents that a question may use, so it changes as well.
  const onSettled = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: documentsKey(organizationId) }),
      queryClient.invalidateQueries({ queryKey: ['organizations', organizationId, 'ai-info'] }),
    ])
  const path = { organization_id: organizationId }

  const upload = useMutation({
    mutationFn: async (file: File) =>
      unwrap(
        await api.POST(DOCUMENTS_PATH, {
          params: { path },
          body: { file: file.name }, // only satisfies the generated type; see bodySerializer
          bodySerializer: () => {
            const form = new FormData()
            form.append('file', file)
            return form
          },
        }),
      ),
    onSettled,
  })
  const download = useMutation({
    mutationFn: async (documentId: string) =>
      unwrap(
        await api.POST(DOWNLOAD_PATH, { params: { path: { ...path, document_id: documentId } } }),
      ),
    // The link answers with "attachment", so the browser saves the file and stays on this page.
    onSuccess: ({ url }) => window.location.assign(url),
  })
  const retry = useMutation({
    mutationFn: async (documentId: string) =>
      unwrap(
        await api.POST(RETRY_PATH, { params: { path: { ...path, document_id: documentId } } }),
      ),
    onSettled,
  })
  const setExternalAI = useMutation({
    mutationFn: async ({ documentId, allowed }: { documentId: string; allowed: boolean }) =>
      unwrap(
        await api.PUT(EXTERNAL_AI_PATH, {
          params: { path: { ...path, document_id: documentId } },
          body: { allowed },
        }),
      ),
    onSettled,
  })
  const remove = useMutation({
    mutationFn: async (documentId: string) =>
      unwrap(
        await api.DELETE(DOCUMENT_PATH, { params: { path: { ...path, document_id: documentId } } }),
      ),
    onSettled,
  })
  return { upload, download, retry, setExternalAI, remove }
}
