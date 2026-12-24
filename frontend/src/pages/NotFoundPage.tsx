import { Link, useLocation, useNavigate } from 'react-router'

import { buttonLook } from '../components/buttonLook'
import { useAuth } from '../features/auth/AuthContext'
import { Page } from '../features/frame/Page'

/** Also for an organization of other people: nobody learns here whether it exists. */
export function NotFoundPage() {
  const navigate = useNavigate()
  const isSignedIn = useAuth().status === 'signed-in'
  // The router counts the pages of this visit. Before the first one there is another website.
  // React does not notice when the history changes, but it does when the location changes.
  useLocation()
  const canGoBack = window.history.state?.idx > 0
  return (
    <Page phoneTitle="Page not found">
      <div className="mx-auto max-w-155 pt-18 lg:pt-[max(2rem,min(25dvh,15.5rem))]">
        <MissingPage />
        <h1 className="mt-6.5 font-display text-[2.25rem] leading-[1.06] font-bold tracking-[-0.024em] text-balance lg:text-[3.4rem]">
          This page could not be found
        </h1>
        <p className="mt-3 max-w-135 text-[1.06rem] text-pretty text-quiet">
          It does not exist, or it belongs to an organization that you are not a member of.
        </p>
        <div className="mt-7 grid gap-3 sm:flex">
          <Link
            to={isSignedIn ? '/organizations' : '/'}
            className={`${buttonLook('main')} h-11.5 px-6`}
          >
            {isSignedIn ? 'Go to your organizations' : 'Go to the start page'}
          </Link>
          {canGoBack && (
            <button
              type="button"
              onClick={() => void navigate(-1)}
              className={`${buttonLook('light')} h-11.5 px-6`}
            >
              Go back
            </button>
          )}
        </div>
      </div>
    </Page>
  )
}

/** A page on which the line that somebody looks for is missing. */
function MissingPage() {
  return (
    <svg aria-hidden="true" viewBox="20 4 128 112" className="w-32.5 lg:w-42">
      <path d="M20 6h66l24 24v84H20z" className="fill-brand-tint" />
      <path
        d="M86 6v24h24M40 44h50a4 4 0 0 1 0 8H40a4 4 0 0 1 0-8zM40 86h32a4 4 0 0 1 0 8H40a4 4 0 0 1 0-8z"
        className="fill-brand/25"
      />
      <rect
        x="35"
        y="62"
        width="60"
        height="15"
        rx="6"
        fill="none"
        className="stroke-brand"
        strokeWidth="2.4"
        strokeDasharray="5 5"
      />
      <circle cx="112" cy="80" r="20" fill="white" className="stroke-brand" strokeWidth="6" />
      <path d="M127 95l15 15" className="stroke-brand" strokeWidth="8" strokeLinecap="round" />
    </svg>
  )
}
