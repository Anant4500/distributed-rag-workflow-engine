import { APP_NAME } from '../brand'
import { buttonLook } from '../components/buttonLook'
import { Logo } from '../components/Logo'

/**
 * Instead of technical text if a mistake in the app stops a page. It uses as little of the app as
 * possible, so that it still works then. The details are in the console of the browser.
 */
export function CrashPage() {
  return (
    <main
      data-color="slate"
      className="grid min-h-dvh place-items-center bg-brand px-5 py-10 text-white"
    >
      <div className="w-full max-w-115">
        <p className="mb-8 flex items-center gap-2.5 font-display text-lg font-bold">
          <Logo className="size-7" />
          {APP_NAME}
        </p>
        <h1 className="font-display text-[2rem] leading-tight font-bold tracking-[-0.02em] text-balance">
          This page has stopped working
        </h1>
        <p className="mt-2.5 mb-7 text-pretty text-white/95">
          This is a mistake in the app, and not yours. What was saved before is still there.
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="h-11.5 cursor-pointer rounded-xl bg-white text-[0.9rem] font-semibold text-brand hover:bg-white/90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
          >
            Load the page again
          </button>
          {/* Not a link of the router, so that everything begins anew. */}
          <a href="/" className={`${buttonLook('main')} h-11.5 bg-white/15 hover:bg-white/25`}>
            Go to the start page
          </a>
        </div>
      </div>
    </main>
  )
}
