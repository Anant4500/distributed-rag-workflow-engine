import { useMutation, useQuery } from '@tanstack/react-query'

import { api, type Schema, unwrap } from '../../api/client'

/** The answer is the same for every address, so nobody learns who has an account. */
export function useForgotPassword() {
  return useMutation({
    mutationFn: async (email: string) => {
      unwrap(await api.POST('/api/v1/auth/password/forgot', { body: { email } }))
      return email
    },
  })
}

/** Which account a link is for. Asked only once, because each time counts. */
export function usePasswordLink(secret: string, enabled: boolean) {
  return useQuery({
    queryKey: ['password-link', secret],
    queryFn: async () => unwrap(await api.POST('/api/v1/auth/password/link', { body: { secret } })),
    enabled,
    retry: false,
    staleTime: Infinity,
  })
}

export function useNewPassword() {
  return useMutation({
    mutationFn: async (body: Schema<'PasswordReset'>) =>
      unwrap(await api.POST('/api/v1/auth/password/reset', { body })),
  })
}

export function useSendConfirmation() {
  return useMutation({
    mutationFn: async () => unwrap(await api.POST('/api/v1/auth/email/send-link')),
  })
}
