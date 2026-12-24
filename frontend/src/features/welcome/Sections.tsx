import { type ReactNode } from 'react'
import { Link } from 'react-router'

import { APP_NAME, AUTHOR, SOURCE_CODE_URL } from '../../brand'
import type { Color } from '../../colors'
import { Icon, type IconName } from '../../components/Icon'
import { CheckDrawing, SearchDrawing, SplitDrawing } from './drawings'

const PAGE = 'mx-auto max-w-360 px-5 md:px-10 xl:px-20'
const HEADING =
  'font-display text-[1.95rem] leading-[1.08] font-bold tracking-[-0.022em] text-balance lg:text-[3.1rem]'

const STEPS: { drawing: ReactNode; title: string; text: string }[] = [
  {
    drawing: <SplitDrawing />,
    title: 'Add your documents',
    text: 'The app reads PDF and text files and splits them into passages.',
  },
  {
    drawing: <SearchDrawing />,
    title: 'Ask in your own words',
    text: 'It searches by meaning, so you don’t need the exact words.',
  },
  {
    drawing: <CheckDrawing />,
    title: 'Check the answer',
    text: 'Numbers in the answer lead to the passages it comes from.',
  },
]

export function HowItWorks() {
  return (
    <section id="how-it-works" className={`${PAGE} scroll-mt-6 pt-14 lg:pt-22`}>
      <h2 className={HEADING}>From a document to an answer</h2>
      <ol className="mt-6 grid gap-6 md:grid-cols-3 lg:mt-10 lg:gap-8.5">
        {STEPS.map(({ drawing, title, text }, index) => (
          <li key={title}>
            <div className="grid place-items-center overflow-hidden rounded-3xl bg-brand-tint py-1 lg:h-58">
              {drawing}
            </div>
            <h3 className="mt-3 font-display text-xl font-bold lg:mt-5 lg:text-[1.44rem]">
              {index + 1}. {title}
            </h3>
            <p className="mt-0.5 text-pretty text-quiet">{text}</p>
          </li>
        ))}
      </ol>
    </section>
  )
}

const REPORT = [
  'Suggest what to search for',
  'Search all documents, several times',
  'Read the passages that fit best',
  'Write the report, with its sources',
]

export function Workflows() {
  return (
    <section
      className={`${PAGE} grid items-center gap-8 pt-18 lg:grid-cols-[minmax(0,1fr)_minmax(0,35rem)] lg:gap-22 lg:pt-22`}
    >
      <div>
        <h2 className={HEADING}>Some questions need more than one search</h2>
        <p className="mt-4 max-w-128 text-quiet lg:text-lg">
          Workflows summarize a whole document, compare up to three, or write a report about a
          topic. You can watch every step, and the result shows its sources too.
        </p>
      </div>
      <div className="rounded-[1.6rem] bg-brand-tint p-6 lg:px-8.5 lg:py-8">
        <h3 className="font-display text-xl font-bold">How a report is made</h3>
        <ol className="mt-4">
          {REPORT.map((step) => (
            <li
              key={step}
              className="relative flex gap-4 pb-4 before:absolute before:top-6.5 before:bottom-0 before:left-3 before:w-0.5 before:bg-brand/25 last:pb-0 last:before:hidden"
            >
              <span className="grid size-6.5 shrink-0 place-items-center rounded-full bg-brand text-white">
                <Icon name="check" className="size-4 stroke-[2.6]" />
              </span>
              {step}
            </li>
          ))}
        </ol>
      </div>
    </section>
  )
}

const OWN: { color: Color; icon: IconName; title: string }[] = [
  { color: 'green', icon: 'documents', title: 'Its own documents' },
  { color: 'blue', icon: 'chat', title: 'Its own chats' },
  { color: 'berry', icon: 'members', title: 'Its own members' },
  { color: 'teal', icon: 'analytics', title: 'Its own numbers' },
]

export function Separation() {
  return (
    <section className={`${PAGE} pt-18 lg:pt-22`}>
      <h2 className={HEADING}>Every organization has a space of its own</h2>
      <ul className="mt-6 grid grid-cols-2 gap-3 lg:mt-10 lg:grid-cols-4 lg:gap-4">
        {OWN.map(({ color, icon, title }) => (
          <li
            key={title}
            data-color={color}
            className="flex h-36 flex-col justify-between rounded-3xl bg-brand p-4.5 text-white lg:h-44 lg:px-6 lg:py-5.5"
          >
            <span className="grid size-10 place-items-center rounded-[0.8rem] bg-white text-brand lg:size-11.5">
              <Icon name={icon} />
            </span>
            <span className="font-display text-lg leading-tight font-bold lg:text-[1.44rem]">
              {title}
            </span>
          </li>
        ))}
      </ul>
      <div className="mt-7 grid gap-5 text-quiet lg:mt-9.5 lg:grid-cols-2 lg:gap-20 lg:text-[1.06rem]">
        <p>
          <strong className="text-ink">Nobody sees the documents of another organization.</strong>{' '}
          The app checks it with every request, and the database checks it again.
        </p>
        <p>
          <strong className="text-ink">You decide what an external AI may read.</strong> It is off
          for every document until an owner or admin allows it.
        </p>
      </div>
    </section>
  )
}

export function Ending() {
  return (
    <div className={PAGE}>
      <section
        data-color="slate"
        className="mt-18 grid items-center gap-6 rounded-[2rem] bg-brand px-6 py-9 text-white sm:flex sm:justify-between lg:mt-26 lg:px-15 lg:py-14.5"
      >
        <h2 className="font-display text-[1.8rem] leading-tight font-bold tracking-[-0.02em] text-balance lg:text-[2.6rem]">
          Try it with your own documents
        </h2>
        <Link
          to="/register"
          className="flex h-13 shrink-0 items-center justify-center rounded-2xl bg-white px-7 font-semibold text-brand hover:bg-white/90 focus-visible:outline-2 focus-visible:outline-offset-3 focus-visible:outline-white"
        >
          Create account
        </Link>
      </section>
      <footer className="flex flex-wrap justify-between gap-x-8 gap-y-2 py-8 text-[0.94rem] text-quiet lg:py-10">
        <p>
          <strong className="font-semibold text-ink">{APP_NAME}</strong> is a portfolio project by{' '}
          <strong className="font-semibold whitespace-nowrap text-ink">{AUTHOR}</strong>, not a
          commercial service.
        </p>
        <a href={SOURCE_CODE_URL} className="underline-offset-4 hover:underline">
          See the code on GitHub
        </a>
      </footer>
    </div>
  )
}
