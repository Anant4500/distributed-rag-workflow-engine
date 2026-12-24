import { Fragment, useEffect, useRef } from 'react'

import type { Schema } from '../api/client'

export type Citation = Schema<'CitationResponse'>

type Piece = { text: string; sources: number[] }

/** "Yes [1][2]. No." becomes "Yes." with the sources 1 and 2, and " No." without any. */
function piecesOf(text: string, known: Set<number>): Piece[] {
  const pieces: Piece[] = [{ text: '', sources: [] }]
  for (const part of text.split(/(\[\d+\])/)) {
    const number = Number(/^\[(\d+)\]$/.exec(part)?.[1])
    const last = pieces[pieces.length - 1]!
    if (!known.has(number)) {
      if (!last.sources.length) {
        last.text += part
        continue
      }
      // Like a footnote, the number comes after the full stop.
      const mark = /^[.,;:!?]*/.exec(part)![0]
      last.text = last.text.trimEnd() + mark
      pieces.push({ text: part.slice(mark.length), sources: [] })
    } else if (pieces.length > 1 && !last.text.trim() && !last.sources.length) {
      pieces.pop() // only a space between two sources
      pieces[pieces.length - 1]!.sources.push(number)
    } else {
      last.sources.push(number)
    }
  }
  return pieces
}

type Block = { marker: string | null; text: string }

/** Paragraphs, and the items of lists, whose marker is "-", "*", "•" or a number. */
function blocksOf(text: string): Block[] {
  return text.split(/\n{2,}/).flatMap((paragraph) => {
    const blocks: Block[] = []
    for (const line of paragraph.split('\n')) {
      const item = /^\s*([-*•]|\d{1,2}[.)])\s+(.*)$/.exec(line)
      const last = blocks.at(-1)
      if (item) blocks.push({ marker: /\d/.test(item[1]!) ? item[1]! : '•', text: item[2]! })
      else if (last) last.text += `\n${line}`
      else blocks.push({ marker: null, text: line })
    }
    return blocks
  })
}

/**
 * An answer: sources such as [3] are small raised numbers that lead to the passage. Only lists and
 * **bold** words are formatted. Nothing that a model wrote is ever interpreted as HTML.
 */
export function CitedText({
  text,
  citations,
  onShow,
}: {
  text: string
  citations: Citation[]
  onShow: (number: number) => void
}) {
  const known = new Set(citations.map((citation) => citation.number))
  // "**30 days [1]**" would tear the two stars apart.
  const tidy = text.replace(/\*\*([^*\n]+?)((?:\s*\[\d+\])+)\*\*/g, '**$1**$2')
  return (
    <div className="wrap-anywhere whitespace-pre-wrap">
      {blocksOf(tidy).map(({ marker, text }, index, blocks) => {
        // The items of a list are closer together than paragraphs.
        const isNextItem = marker !== null && blocks[index - 1]?.marker
        const space = index === 0 ? '' : isNextItem ? 'mt-[0.2em]' : 'mt-[0.7em]'
        const content = piecesOf(text, known).map((piece, at) => (
          <CitedPiece key={at} piece={piece} onShow={onShow} />
        ))
        return marker ? (
          <div key={index} className={`flex gap-[0.6em] ${space}`}>
            <span className="shrink-0 font-bold text-brand">{marker}</span>
            <p className="min-w-0">{content}</p>
          </div>
        ) : (
          <p key={index} className={space}>
            {content}
          </p>
        )
      })}
    </div>
  )
}

function CitedPiece({ piece, onShow }: { piece: Piece; onShow: (number: number) => void }) {
  if (!piece.sources.length) return <Formatted text={piece.text} />
  // A number must not begin a new line, so it stays with the last word. Very long ones may break.
  const said = piece.text.trimEnd()
  const lastWord = /[^\s*]{0,14}$/.exec(said)?.[0] ?? ''
  return (
    <>
      <Formatted text={said.slice(0, said.length - lastWord.length)} />
      <span className="whitespace-nowrap">
        {lastWord}
        <span className="relative -top-[0.42em] ml-0.5 text-[0.78em] leading-none font-bold text-brand">
          {piece.sources.map((number, position) => (
            <Fragment key={number}>
              {position > 0 && ', '}
              <button
                type="button"
                aria-label={`Show source ${number}`}
                onClick={() => onShow(number)}
                className="relative cursor-pointer rounded-xs after:absolute after:-inset-x-1 after:-inset-y-2 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
              >
                {number}
              </button>
            </Fragment>
          ))}
        </span>
      </span>
    </>
  )
}

/** Every second part is one that stood between two stars. */
const Formatted = ({ text }: { text: string }) =>
  text
    .split(/\*\*([^*\n]+)\*\*/)
    .map((part, index) =>
      index % 2 ? <strong key={index}>{part}</strong> : <Fragment key={index}>{part}</Fragment>,
    )

/**
 * `shown` is the source that somebody has just chosen in the text. If they are `isShort`, only the
 * chosen one, or one that was clicked, shows all of its text.
 */
export function SourceList({
  citations,
  shown,
  isShort = false,
}: {
  citations: Citation[]
  shown?: { number: number } | undefined
  isShort?: boolean
}) {
  return (
    <ol className={isShort ? '' : 'divide-y divide-brand/20'}>
      {citations.map((citation) => (
        <Source
          key={citation.number}
          citation={citation}
          shown={shown?.number === citation.number ? shown : undefined}
          isShort={isShort}
        />
      ))}
    </ol>
  )
}

const GONE = 'This passage is no longer available.'

function Source({
  citation: { number, filename, page_number, snippet },
  shown,
  isShort,
}: {
  citation: Citation
  shown: object | undefined
  isShort: boolean
}) {
  const passage = useRef<HTMLDivElement>(null)
  // Also scrolls to it, and lets a screen reader read it. Choosing it again gives a new object.
  useEffect(() => {
    if (shown) passage.current?.focus()
  }, [shown])
  return (
    <li className={isShort ? '' : 'py-2.5 first:pt-0 last:pb-0'}>
      <div
        ref={passage}
        tabIndex={-1}
        className={`group -mx-3 rounded-xl px-3 transition-colors outline-none focus:bg-brand/10 ${isShort ? 'cursor-pointer py-1.75' : 'py-2.5'}`}
      >
        <h3 className="flex gap-3 text-[0.9rem] leading-normal font-semibold">
          <span className="min-w-2.5 text-base leading-snug font-bold text-brand">
            <span className="sr-only">Source </span>
            {number}
          </span>
          <span className="min-w-0 wrap-anywhere">
            {filename ?? 'Deleted document'}
            {page_number !== null && `, page ${page_number}`}
          </span>
        </h3>
        {isShort ? (
          <p className="mt-1 line-clamp-3 text-[0.85rem] leading-normal wrap-anywhere text-ink/85 group-focus:line-clamp-none group-focus:whitespace-pre-line">
            {snippet ?? GONE}
          </p>
        ) : (
          <div className="mt-1.5 space-y-2 text-[0.9rem] leading-relaxed wrap-anywhere whitespace-pre-wrap">
            {(snippet ?? GONE).split(/\n{2,}/).map((text, index) => (
              <p key={index}>{text}</p>
            ))}
          </div>
        )}
      </div>
    </li>
  )
}
