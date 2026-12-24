import { Link } from 'react-router'

import { APP_NAME } from '../../brand'
import { Logo } from '../../components/Logo'
import { type Example, EXAMPLES } from './examples'

const BUTTON =
  'flex h-12 items-center justify-center rounded-2xl px-7 font-semibold focus-visible:outline-2 focus-visible:outline-offset-3 focus-visible:outline-white lg:h-13.5'

/** The colored start of the page. Choosing an organization changes the color of the whole page. */
export function Hero({
  example,
  onChoose,
}: {
  example: Example
  onChoose: (example: Example) => void
}) {
  return (
    <section
      aria-labelledby="welcome"
      className="bg-brand pt-25 text-white transition-colors duration-500 motion-reduce:transition-none lg:pt-35"
    >
      <div className="mx-auto grid max-w-360 px-5 md:px-10 lg:min-h-171.5 lg:grid-cols-[minmax(0,59fr)_minmax(0,62fr)] lg:gap-16 xl:px-20">
        <div className="flex flex-col lg:pt-2.5 lg:pb-11">
          <h1
            id="welcome"
            className="font-display text-[2.6rem] leading-none text-balance font-bold tracking-[-0.026em] sm:text-6xl lg:text-[clamp(3.4rem,5.4vw,4.9rem)]"
          >
            Ask your <br className="hidden lg:block" />
            documents. <br />
            Get answers <br className="hidden lg:block" />
            you can check.
          </h1>
          <p className="mt-4 max-w-133 text-pretty text-white/95 sm:text-lg lg:mt-7 lg:text-[1.18rem] lg:leading-relaxed">
            {APP_NAME} answers questions about the documents of your organization and shows the
            passages it used. If it finds nothing, it says so.
          </p>
          <div className="mt-5 grid gap-3 sm:flex lg:mt-8">
            <Link to="/register" className={`${BUTTON} bg-white text-brand hover:bg-white/90`}>
              Create account
            </Link>
            <Link
              to="/login"
              className={`${BUTTON} hidden border-[1.5px] border-white/65 hover:bg-white/10 sm:flex`}
            >
              Sign in
            </Link>
          </div>
          <Organizations chosen={example} onChoose={onChoose} />
        </div>
        <Answer example={example} />
      </div>
    </section>
  )
}

function Organizations({
  chosen,
  onChoose,
}: {
  chosen: Example
  onChoose: (example: Example) => void
}) {
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-3 py-6 lg:mt-auto lg:pt-12 lg:pb-0">
      <p id="colors" className="text-[0.94rem] leading-snug lg:w-48">
        Every organization has its own color. Try it.
      </p>
      <div role="group" aria-labelledby="colors" className="flex gap-3">
        {EXAMPLES.map((example) => (
          <button
            key={example.color}
            type="button"
            data-color={example.color}
            aria-label={example.organization}
            aria-pressed={example === chosen}
            title={example.organization}
            onClick={() => onChoose(example)}
            className="size-11 cursor-pointer rounded-[0.8rem] bg-brand font-display text-lg font-bold ring-[1.5px] ring-white/45 hover:ring-white focus-visible:outline-2 focus-visible:outline-offset-6 focus-visible:outline-white aria-pressed:outline-[2.5px] aria-pressed:outline-offset-3 aria-pressed:outline-white aria-pressed:ring-0"
          >
            {example.organization[0]}
          </button>
        ))}
      </div>
    </div>
  )
}

/** The proof: a question, its answer and the source, on a part of the white page below. */
function Answer({ example }: { example: Example }) {
  return (
    <figure className="-mx-2 rounded-t-3xl bg-white px-5 pt-5 pb-8 text-ink md:mx-0 lg:joins-below lg:px-10 lg:pt-9.5">
      <div aria-live="polite">
        <p className="ml-auto w-fit max-w-108 rounded-[1.2rem] rounded-br-[0.3rem] bg-brand px-4 py-3 text-[0.94rem] leading-normal text-white transition-colors duration-500 motion-reduce:transition-none lg:px-5 lg:py-3.5 lg:text-[1.06rem]">
          {example.question}
        </p>
        <p className="my-4 leading-relaxed lg:mt-7 lg:mb-8 lg:text-[1.3rem]">
          {example.answer}
          <sup className="ml-0.5 text-[0.72em] font-bold text-brand">1</sup>
        </p>
        <div className="rounded-[1.25rem] bg-brand-tint px-4.5 py-4 transition-colors duration-500 motion-reduce:transition-none lg:px-6 lg:pt-5.5 lg:pb-6">
          <h2 className="font-display text-[1.06rem] font-bold">Source of this answer</h2>
          <p className="mt-2.5 flex gap-2.5 text-[0.94rem] font-semibold">
            <span className="text-brand">1</span>
            {example.filename}
          </p>
          <p className="mt-1.5 text-[0.9rem] leading-[1.7] lg:text-[0.97rem]">{example.passage}</p>
        </div>
      </div>
      <figcaption className="mt-4 text-[0.84rem] text-quiet">
        An example with the documents of a made-up company.
      </figcaption>
    </figure>
  )
}

/** Lies over the start of the page. */
export function WelcomeHeader() {
  return (
    <header className="absolute inset-x-0 top-0 text-white">
      <div className="mx-auto flex h-19 max-w-360 items-center gap-3 px-5 md:px-10 lg:h-23 xl:px-20">
        <Logo className="size-7 lg:size-8.5" />
        <span className="grow font-display text-lg font-bold lg:text-[1.375rem]">{APP_NAME}</span>
        <nav aria-label="Main" className="flex items-center gap-7.5 font-semibold">
          <a href="#how-it-works" className="hidden hover:underline md:block">
            How it works
          </a>
          <Link to="/login" className="hover:underline">
            Sign in
          </Link>
          <Link
            to="/register"
            className="hidden h-11 items-center rounded-xl bg-white px-5 text-brand hover:bg-white/90 focus-visible:outline-2 focus-visible:outline-offset-3 focus-visible:outline-white md:flex"
          >
            Create account
          </Link>
        </nav>
      </div>
    </header>
  )
}
