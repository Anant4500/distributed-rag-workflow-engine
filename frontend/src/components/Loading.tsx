/** Appears only if it takes longer than a moment, so that fast pages do not flicker. */
export function Loading() {
  return <p className="appears-late text-quiet">Loading…</p>
}
