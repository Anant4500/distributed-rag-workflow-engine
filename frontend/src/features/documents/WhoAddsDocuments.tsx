import { Link } from 'react-router'

/** For members, in the place where the others add documents. */
export function WhoAddsDocuments({ organizationId }: { organizationId: string }) {
  return (
    <div className="space-y-2.5 text-[0.92rem] text-pretty text-ink/80">
      <p>Editors, admins and owners add the documents, because all answers are based on them.</p>
      <p>
        Is something missing or outdated?{' '}
        <Link
          to={`/organizations/${organizationId}/members`}
          className="rounded-sm font-semibold text-brand hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
        >
          See whom you can ask
        </Link>
      </p>
    </div>
  )
}
