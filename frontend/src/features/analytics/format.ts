/** How numbers are written on the Analytics page. `null` means "not known", never zero. */

export const NOT_KNOWN = 'Not known'

export const count = (value: number) => value.toLocaleString('en-GB')

/** "1 question", "2 questions" */
export const counted = (value: number, noun: string) =>
  `${count(value)} ${noun}${value === 1 ? '' : 's'}`

export function duration(ms: number | null): string {
  if (ms === null) return NOT_KNOWN
  if (ms < 5) return '< 0.01 s'
  if (ms < 995) return `${(ms / 1000).toFixed(2)} s`
  const seconds = ms / 1000
  if (seconds < 59.95) return `${seconds.toFixed(1)} s`
  const whole = Math.round(seconds)
  return `${Math.floor(whole / 60)} min ${whole % 60} s`
}

export function share(part: number, whole: number): string {
  if (whole === 0) return NOT_KNOWN
  const percent = (part / whole) * 100
  // Rounding must not hide the few exceptions: 1 of 1,000 is not 0%, and 999 are not 100%.
  if (percent > 0 && percent < 1) return '< 1%'
  if (percent > 99 && percent < 100) return '> 99%'
  return `${Math.round(percent)}%`
}

export function dollars(value: number | null): string {
  if (value === null) return NOT_KNOWN
  if (value > 0 && value < 0.0001) return '< $0.0001'
  // One question costs far less than a cent, so small amounts need more digits.
  return `$${value.toFixed(value === 0 || value >= 1 ? 2 : 4)}`
}

/** The server sends a plain date such as "2026-12-23". Without a time it would be read as UTC. */
export const shortDay = (day: string) =>
  new Date(`${day}T00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })

const REASONS: Record<string, string> = {
  // Questions
  ai_budget_reached: 'Daily AI requests of the organization used up',
  model_quota_exceeded: 'Usage limit of the AI provider reached',
  model_timeout: 'The AI model took too long',
  model_request_too_large: 'Question and passages too long for the AI model',
  model_declined: 'The AI model declined to answer',
  model_incomplete: 'The answer was cut off',
  model_misconfigured: 'The AI model is not set up correctly',
  model_unavailable: 'The AI model was not available',
  model_unverified: 'The answer could not be verified',
  // Documents
  no_text: 'No text found, for example in a scanned document',
  password_protected: 'Protected with a password',
  unreadable_file: 'File damaged or not readable',
  too_long: 'Document too long',
  file_missing: 'The stored file is missing',
  timed_out: 'Processing took too long',
  processing_failed: 'Unexpected error while processing',
}

export const reasonText = (code: string) => REASONS[code] ?? `Other reason (${code})`
