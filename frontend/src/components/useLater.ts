import { useEffect, useState } from 'react'

/** The value once it has not changed for a moment, so that not every typed letter is sent. */
export function useLater<T>(value: T, milliseconds = 250): T {
  const [later, setLater] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setLater(value), milliseconds)
    return () => clearTimeout(timer)
  }, [value, milliseconds])
  return later
}
