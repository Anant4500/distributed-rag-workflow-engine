/** A document with a folded corner. Its lines have the color of the area around it. */
export function Logo({ className = 'size-8' }: { className?: string }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 38 38" className={className}>
      <path d="M7 4h15l9 9v21H7z" className="fill-white" />
      <path d="M22 4v9h9" className="fill-brand/40 transition-colors duration-500" />
      <path
        d="M12.5 19.5h13M12.5 26h8"
        className="stroke-brand transition-colors duration-500"
        strokeWidth="2.8"
        strokeLinecap="round"
      />
    </svg>
  )
}
