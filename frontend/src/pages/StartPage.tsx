import { useEffect, useState } from 'react'

import { useAuth } from '../features/auth/AuthContext'
import { HomePage } from './HomePage'
import { WelcomePage } from './WelcomePage'

const TRY_AGAIN_AFTER = 5_000

/** The address "/": the organizations of people who are signed in, and what the app is for all others. */
export function StartPage() {
  const { status, retry } = useAuth()
  const [isFirstTry, setIsFirstTry] = useState(true)

  // The server may only be starting. Until it answers, nobody knows who is signed in.
  useEffect(() => {
    if (status !== 'error') return
    const timer = setTimeout(() => {
      setIsFirstTry(false)
      retry()
    }, TRY_AGAIN_AFTER)
    return () => clearTimeout(timer)
  }, [status, retry])

  if (status === 'signed-in') return <HomePage />
  // Visitors do not have to wait for a slow server, and others do not see this page for a moment.
  return (
    <div className={status === 'loading' && isFirstTry ? 'appears-late' : undefined}>
      <WelcomePage />
    </div>
  )
}
