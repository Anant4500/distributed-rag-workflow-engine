/** The colors that an organization can have. Their values are in `index.css`. */
export const COLORS = ['green', 'blue', 'berry', 'ochre', 'teal', 'violet', 'rust', 'olive'] as const

export type Color = (typeof COLORS)[number]
