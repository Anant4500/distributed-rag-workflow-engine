import { Link } from 'react-router'

import { useAuth } from '../features/auth/AuthContext'
import { Page } from '../features/frame/Page'

/** Also for an organization of other people: nobody learns here whether it exists. */
export function NotFoundPage() {
  const isSignedIn = useAuth().status === 'signed-in'
  return (
    <Page phoneTitle="Page not found">
      <div className="mx-auto max-w-135 pt-10 lg:pt-[28dvh]">
        <h1 className="font-display text-[2.25rem] leading-[1.06] font-bold tracking-[-0.024em] text-balance lg:text-[3.4rem]">
          This page could not be found
        </h1>
        <p className="mt-3 text-[1.06rem] text-pretty text-quiet">
          It does not exist, or it belongs to an organization that you are not a member of.
        </p>
        <Link
          to={isSignedIn ? '/organizations' : '/'}
          className="mt-7 flex h-11.5 items-center justify-center rounded-[0.81rem] bg-brand px-6 font-semibold text-white hover:bg-brand-deep focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand sm:w-fit"
        >
          {isSignedIn ? 'Go to your organizations' : 'Go to the start page'}
        </Link>
      </div>
    </Page>
  )
}
