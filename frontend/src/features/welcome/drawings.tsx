/** Three small drawings of what the app does with a document. The text below them says the same. */

const DRAWING = 'h-39 lg:h-52.5'
const LINE = 'fill-ink/15'
const ON_COLOR = 'fill-white/75'

function Line({ x, y, width, className }: { x: number; y: number; width: number; className: string }) {
  return <rect x={x} y={y} width={width} height="6" rx="3" className={className} />
}

/** Four passages of a document, some of which were found. */
function Passages({ found }: { found: number[] }) {
  return [70, 88, 60, 80].map((width, index) => {
    const y = 18 + index * 46
    const isFound = found.includes(index)
    const line = isFound ? ON_COLOR : LINE
    return (
      <g key={index}>
        <rect
          x="184"
          y={y}
          width="132"
          height="38"
          rx="9"
          className={isFound ? 'fill-brand' : 'fill-white'}
        />
        <Line x={197} y={y + 11} width={100} className={line} />
        <Line x={197} y={y + 22} width={width} className={line} />
      </g>
    )
  })
}

export function SplitDrawing() {
  return (
    <svg aria-hidden="true" viewBox="0 0 330 210" className={DRAWING}>
      <path d="M20 20h78l26 26v146H20z" className="fill-white" />
      <path d="M98 20v26h26" className="fill-ink/10" />
      {[70, 62, 44, 70, 56, 66, 70, 38].map((width, index) => (
        <Line
          key={index}
          x={36}
          y={62 + index * 14 + (index > 2 ? 8 : 0) + (index > 5 ? 6 : 0)}
          width={width}
          className={LINE}
        />
      ))}
      <path
        d="M138 106h28M157 96l10 10-10 10"
        className="fill-none stroke-brand"
        strokeWidth="3"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <Passages found={[]} />
    </svg>
  )
}

export function SearchDrawing() {
  return (
    <svg aria-hidden="true" viewBox="0 0 330 210" className={DRAWING}>
      <rect x="14" y="80" width="118" height="50" rx="14" className="fill-white" />
      <Line x={30} y={95} width={86} className="fill-brand" />
      <Line x={30} y={108} width={56} className="fill-brand" />
      <path
        d="M138 98C160 90 158 40 180 37M138 110c22 6 24 60 42 65"
        className="fill-none stroke-brand"
        strokeWidth="3"
        strokeLinecap="round"
      />
      <Passages found={[0, 3]} />
    </svg>
  )
}

export function CheckDrawing() {
  return (
    <svg aria-hidden="true" viewBox="0 0 330 210" className={DRAWING}>
      <rect x="30" y="16" width="270" height="86" rx="16" className="fill-white" />
      <Line x={50} y={36} width={220} className="fill-ink/30" />
      <Line x={50} y={52} width={176} className="fill-ink/30" />
      <Line x={50} y={74} width={120} className="fill-ink/30" />
      <g className="fill-brand text-base font-bold">
        <text x="233" y="58">
          1
        </text>
        <text x="177" y="80">
          2
        </text>
      </g>
      {[30, 170].map((x, index) => (
        <g key={x}>
          <rect x={x} y="122" width="130" height="72" rx="14" className="fill-brand" />
          <text x={x + 15} y="148" className="fill-white font-bold">
            {index + 1}
          </text>
          <Line x={x + 34} y={138} width={76} className={ON_COLOR} />
          <Line x={x + 15} y={160} width={98} className={ON_COLOR} />
          <Line x={x + 15} y={174} width={70} className={ON_COLOR} />
        </g>
      ))}
    </svg>
  )
}
