/** The headings of the parts of a page. */
export const PART = 'font-display text-[1.19rem] leading-tight font-bold'

/** "1 person", "2 people" */
export const people = (count: number) => (count === 1 ? '1 person' : `${count} people`)
