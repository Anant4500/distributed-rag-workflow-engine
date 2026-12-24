/** A few choices next to each other, of which one is always chosen. */
export function Segments<Value extends string>({
  label,
  options,
  value,
  onChange,
  className = '',
}: {
  label: string
  options: { value: Value; text: string }[]
  value: Value
  onChange: (value: Value) => void
  className?: string
}) {
  return (
    <div role="group" aria-label={label} className={`flex rounded-xl bg-brand-tint p-1 ${className}`}>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
          className="h-8 grow cursor-pointer rounded-[0.56rem] px-3.5 text-sm font-semibold whitespace-nowrap text-quiet hover:text-brand focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand aria-pressed:bg-brand aria-pressed:text-white"
        >
          {option.text}
        </button>
      ))}
    </div>
  )
}
