/** Turns something on or off at once. `labelledBy` and `describedBy` are the ids of its texts. */
export function Switch({
  isOn,
  labelledBy,
  describedBy,
  disabled,
  onClick,
}: {
  isOn: boolean
  labelledBy: string
  describedBy?: string
  disabled: boolean
  onClick: () => void
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={isOn}
      aria-labelledby={labelledBy}
      aria-describedby={describedBy}
      disabled={disabled}
      onClick={onClick}
      className="group h-6.5 w-11 shrink-0 cursor-pointer rounded-full bg-quiet/70 p-0.75 transition-colors aria-checked:bg-brand focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
    >
      <span className="block size-5 rounded-full bg-white transition-transform group-aria-checked:translate-x-4.5" />
    </button>
  )
}
