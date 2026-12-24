/** The first letter of a name. `[...name]` keeps characters together that `name[0]` would cut. */
export const initial = (name: string) => ([...name.trim()][0] ?? '?').toUpperCase()
