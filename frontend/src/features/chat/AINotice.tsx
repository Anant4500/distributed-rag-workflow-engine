import { providerInfo } from './providers'
import type { AIInfo } from './queries'

/** Where texts are sent. `subject` says what this page sends, such as "Questions and answers". */
export function AINotice({
  info,
  subject,
  usesBackup,
  testMode,
}: {
  info: AIInfo
  subject: string
  usesBackup: boolean
  testMode: string
}) {
  const ids = usesBackup ? [info.provider, info.second_provider] : [info.provider]
  const providers = ids.flatMap((id) => (id ? [providerInfo(id)] : []))
  const names = providers.map((provider) => provider.name).join(' and ')
  if (!info.is_external) {
    return (
      <p role="note" className="rounded-lg border border-slate-200 bg-white p-4 text-slate-600">
        Test mode: no AI model is connected, and nothing leaves this server. {testMode}
      </p>
    )
  }
  if (!info.is_free_tier) {
    return (
      <p role="note" className="rounded-lg border border-slate-200 bg-white p-4">
        What you enter, and passages from allowed documents, are sent to {names}.
      </p>
    )
  }
  return (
    <div role="note" className="rounded-lg border border-amber-300 bg-amber-50 p-4 text-amber-950">
      <p className="font-semibold">Do not enter confidential or personal information.</p>
      <p className="mt-1">
        {subject} here use the free tier of {names}.
        {providers.length > 1 && ' Each question can go to one of them, or to both.'}
      </p>
      {providers.map((provider) => (
        <p key={provider.name} className="mt-1">
          {provider.freeTier}
        </p>
      ))}
    </div>
  )
}
