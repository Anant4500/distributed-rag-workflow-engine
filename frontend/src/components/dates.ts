const startOfDay = (date: Date) => new Date(date).setHours(0, 0, 0, 0)

/** "Today", "Yesterday", "21 Dec", or "21 Dec 2025" for another year. */
export function dayOf(moment: string): string {
  const date = new Date(moment)
  const now = new Date()
  const daysAgo = Math.round((startOfDay(now) - startOfDay(date)) / 86_400_000)
  if (daysAgo === 0) return 'Today'
  if (daysAgo === 1) return 'Yesterday'
  return date.getFullYear() === now.getFullYear()
    ? date.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
    : fullDay(moment)
}

/** "21 Dec 2026" */
export const fullDay = (moment: string) =>
  new Date(moment).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
