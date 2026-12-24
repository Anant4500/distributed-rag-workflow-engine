import { CopyIcon } from '../../components/CopyButton'

/** The organization ID, large enough to read it out on the phone. */
export function CodeBox({ code }: { code: string }) {
  return (
    <p className="flex min-h-12.5 items-center gap-2 rounded-xl bg-brand-tint py-1.5 pr-1.5 pl-4 text-[1.06rem] font-bold tracking-wide in-data-panel:bg-white">
      <span className="min-w-0 grow wrap-anywhere">{code}</span>
      <CopyIcon text={code} what="the organization ID" />
    </p>
  )
}
