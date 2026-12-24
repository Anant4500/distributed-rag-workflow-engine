import { useQuery } from '@tanstack/react-query'

import { buttonLook } from '../../components/buttonLook'
import { Problem } from '../../components/fields'
import { Icon } from '../../components/Icon'
import { useAuth } from './AuthContext'
import { useSendConfirmation } from './accountLinks'

/** For people who have not opened the link in their email yet. Nothing for everybody else. */
export function ConfirmNotice({ isLarge = false }: { isLarge?: boolean }) {
  const { user, reloadUser } = useAuth()
  const send = useSendConfirmation()
  const isNeeded = user?.must_confirm_email ?? false
  // The link is often opened in another tab, or on the phone. Then this page goes on by itself.
  useQuery({
    queryKey: ['me'],
    queryFn: async () => {
      await reloadUser()
      return null
    },
    enabled: isNeeded,
    initialData: null,
    staleTime: 5000,
    refetchInterval: 10_000,
    refetchOnWindowFocus: 'always',
  })
  if (!isNeeded) return null
  return (
    <section
      data-panel
      aria-label="Confirm your email address"
      className={`rounded-[1.375rem] bg-brand-tint ${isLarge ? 'p-6 md:p-8' : 'px-4.5 py-4.75'}`}
    >
      <Icon name="mail" className={`text-brand ${isLarge ? 'mb-4 size-8.5' : 'mb-2.5 size-6.5'}`} />
      <h2 className={`font-display leading-tight font-bold ${isLarge ? 'text-2xl' : 'text-lg'}`}>
        Confirm your email address
      </h2>
      <p
        className={`mt-1.5 mb-4 text-pretty text-quiet wrap-anywhere ${isLarge ? 'max-w-120' : 'text-[0.92rem]'}`}
      >
        We sent a link to <strong className="text-ink">{user?.email}</strong>. Open it, and you can
        join or create an organization.
      </p>
      {send.error && (
        <div className="mb-3.5">
          <Problem>{send.error.message}</Problem>
        </div>
      )}
      {send.isSuccess ? (
        <p role="status" className="text-[0.92rem] font-semibold text-pretty text-brand">
          A new link is on its way. Please look into your spam folder as well.
        </p>
      ) : (
        <button
          type="button"
          disabled={send.isPending}
          onClick={() => send.mutate()}
          className={buttonLook('light')}
        >
          {send.isPending ? 'Please wait…' : 'Send the link again'}
        </button>
      )}
    </section>
  )
}
