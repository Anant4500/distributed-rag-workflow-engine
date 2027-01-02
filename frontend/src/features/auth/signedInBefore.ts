const KEY = 'signed-in-before'

/**
 * Whether somebody was signed in with this browser when it was last used. Only a hint for what to show first
 * and no proof of anything: the server decides, as always. It says nothing about who it was.
 */
export function wasSignedIn(): boolean {
  try {
    return localStorage.getItem(KEY) !== null
  } catch {
    return true // the browser forbids it, so nobody knows
  }
}

export function rememberSignedIn(isSignedIn: boolean) {
  try {
    if (isSignedIn) localStorage.setItem(KEY, 'yes')
    else localStorage.removeItem(KEY)
  } catch {
    // Without the hint, everything works, and the first page appears a little later.
  }
}
