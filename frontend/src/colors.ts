import type { components } from './api/schema.d.ts'

/** The color of an organization. What each one looks like is in `index.css`. */
export type Color = components['schemas']['Color']

// The type makes sure that this is exactly the list of the server.
const ALL: Record<Color, true> = {
  green: true,
  blue: true,
  berry: true,
  ochre: true,
  teal: true,
  violet: true,
  rust: true,
  olive: true,
}

export const COLORS = Object.keys(ALL) as Color[]
