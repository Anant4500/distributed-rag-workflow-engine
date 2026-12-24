import { type ReactNode, useState } from 'react'

import { Icon } from '../../components/Icon'
import { useUploads } from './uploads'

/** Files can be dropped here. A click opens the window to choose them. */
export function DropZone({ className, children }: { className: string; children: ReactNode }) {
  const { add, choose } = useUploads()
  const [isOver, setIsOver] = useState(false)
  return (
    <button
      type="button"
      onClick={choose}
      onDragOver={(event) => {
        event.preventDefault()
        setIsOver(true)
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setIsOver(false)
      }}
      onDrop={(event) => {
        event.preventDefault()
        setIsOver(false)
        add(Array.from(event.dataTransfer.files))
      }}
      className={`group grid w-full cursor-pointer place-content-center justify-items-center border-2 border-dashed border-brand/45 p-5 text-center focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand ${isOver ? 'bg-brand/15' : 'bg-brand-tint hover:bg-brand/8'} ${className}`}
    >
      <Icon name="upload" className="size-9 text-brand" />
      {children}
    </button>
  )
}
