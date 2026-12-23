import { CopyButton } from '../../components/CopyButton'
import { Card, ErrorNote } from '../../components/ui'
import { useJoining, useJoiningActions } from './joining'

/** The ID that people enter once to join. Only owners can change anything here. */
export function OrganizationIdCard({
  organizationId,
  isOwner,
}: {
  organizationId: string
  isOwner: boolean
}) {
  const { data: joining, error } = useJoining(organizationId)
  const { replaceId, setOpen } = useJoiningActions(organizationId)
  const actionError = replaceId.error ?? setOpen.error

  if (error) return <ErrorNote>{error.message}</ErrorNote>
  if (!joining) return null

  return (
    <Card>
      <h2 className="text-lg font-semibold">Organization ID</h2>
      <p className="mt-2 flex flex-wrap items-center gap-4">
        <span className="font-mono text-lg tracking-wide">{joining.organization_code}</span>
        <CopyButton text={joining.organization_code} label="Copy" what="the organization ID" />
        {isOwner && (
          <button
            type="button"
            className="text-sm text-red-700 hover:underline disabled:opacity-50"
            disabled={replaceId.isPending}
            onClick={() => {
              const question =
                'Replace the organization ID?\n\nThe old one stops working at once. Open invitations need the new one as well. Members notice nothing.'
              if (window.confirm(question)) replaceId.mutate()
            }}
          >
            Replace
          </button>
        )}
      </p>
      <p className="mt-2 text-sm text-slate-600">
        People enter it once, when they join. It is not a password: replace it if too many people
        know it.
      </p>
      {isOwner ? (
        <label className="mt-3 flex w-fit items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={joining.is_open}
            disabled={setOpen.isPending}
            onChange={(event) => setOpen.mutate(event.target.checked)}
          />
          People without an invitation may ask to join
        </label>
      ) : (
        <p className="mt-3 text-sm text-slate-600">
          {joining.is_open
            ? 'People without an invitation may ask to join.'
            : 'Only people with an invitation can join.'}
        </p>
      )}
      {actionError && (
        <div className="mt-3">
          <ErrorNote>{actionError.message}</ErrorNote>
        </div>
      )}
    </Card>
  )
}
